"""Owner-approved bibliographic lookups (BRIEF.md section 12).

A lookup sends ONE identifier (a DOI or PMID) or a title string to Crossref, OpenAlex or PubMed,
never anything from the documents' text, and maps the answer onto Synoptic's metadata fields.
`plan()` says exactly what would be sent before anything is sent; nothing is written to the
database unless the caller passes the result to `apply()`, which goes through the gateway.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from . import __version__, gateway

SOURCES = ("crossref", "openalex", "pubmed")
KINDS = ("doi", "pmid", "title")
BASES = {  # env var that overrides the base URL (tests and mirrors), default base URL
    "crossref": ("SYNOPTIC_CROSSREF_URL", "https://api.crossref.org"),
    "openalex": ("SYNOPTIC_OPENALEX_URL", "https://api.openalex.org"),
    "pubmed": ("SYNOPTIC_PUBMED_URL", "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"),
}
TIMEOUT = 20
LOOKUP_FIELDS = ("title", "authors", "year", "doi", "pmid", "url", "container", "publisher",
                 "volume", "issue", "page_range", "csl_type")

CROSSREF_TYPES = {"journal-article": "article-journal", "book-chapter": "chapter", "book": "book",
                  "monograph": "book", "edited-book": "book", "reference-book": "book",
                  "book-part": "chapter", "book-section": "chapter", "proceedings-article": "paper-conference",
                  "posted-content": "article", "dissertation": "thesis", "report": "report",
                  "report-component": "report", "dataset": "dataset", "reference-entry": "entry-encyclopedia",
                  "peer-review": "review", "standard": "document", "component": "document"}
OPENALEX_TYPES = {"article": "article-journal", "book-chapter": "chapter", "book": "book",
                  "dataset": "dataset", "dissertation": "thesis", "preprint": "article", "review": "review",
                  "report": "report", "standard": "document", "editorial": "article-journal",
                  "letter": "article-journal", "erratum": "article-journal", "paratext": "document",
                  "reference-entry": "entry-encyclopedia", "peer-review": "review"}


class LookupFailed(RuntimeError):
    """The service could not be reached, refused, or had no record."""


@dataclass
class Plan:
    kind: str           # doi | pmid | title
    value: str          # exactly what will be sent
    sources: list[str]  # tried in order (a DOI falls back from Crossref to OpenAlex)

    def hosts(self) -> list[str]:
        return [urllib.parse.urlsplit(base_url(s)).netloc for s in self.sources]

    def describe(self) -> str:
        what = {"doi": "the DOI", "pmid": "the PubMed ID", "title": "the title text"}[self.kind]
        first, *rest = self.hosts()
        route = first + "".join(f" (then to {h} if {first} has no record)" for h in rest)
        return f"Will send {what} {self.value!r} to {route}. Nothing else from your library is sent."


@dataclass
class Candidate:
    source: str
    fields: dict
    url: str = ""                       # the request that produced it
    extra: dict = field(default_factory=dict)

    def summary(self) -> str:
        f = self.fields
        bits = [f.get("title") or "(untitled)"]
        if f.get("year"):
            bits.append(f"({f['year']})")
        if f.get("authors"):
            a = f["authors"].split("; ")
            bits.append("— " + a[0] + (" et al." if len(a) > 1 else ""))
        if f.get("container"):
            bits.append(f"· {f['container']}")
        if f.get("doi"):
            bits.append(f"· doi:{f['doi']}")
        return " ".join(bits)


# ------------------------------------------------------------------ plumbing

def base_url(source: str) -> str:
    env, default = BASES[source]
    return (os.environ.get(env) or default).rstrip("/")


def user_agent() -> str:
    ua = f"synoptic/{__version__} (local research tool)"
    contact = os.environ.get("SYNOPTIC_CONTACT", "").strip()
    return ua + (f"; mailto:{contact}" if contact else "")


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback stand-ins skip proxies


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept": "application/json"})
    parts = urllib.parse.urlsplit(url)
    host = parts.netloc
    open_ = _DIRECT.open if parts.hostname in ("localhost", "127.0.0.1", "::1") else urllib.request.urlopen
    try:
        with open_(req, timeout=TIMEOUT) as resp:
            body = resp.read(5_000_000)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise LookupFailed(f"{host} has no record for this identifier (HTTP 404)") from None
        raise LookupFailed(f"{host} answered HTTP {e.code} {e.reason}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise LookupFailed(f"could not reach {host}: {reason}") from None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise LookupFailed(f"{host} did not answer with JSON") from None


def _q(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def _family_given(display: str) -> str:
    """'Jane Q. Smith' -> 'Smith, Jane Q.'; a single word stays as it is."""
    parts = display.split()
    if len(parts) < 2:
        return display.strip()
    return f"{parts[-1]}, {' '.join(parts[:-1])}"


def _authors(names: list[str]) -> str | None:
    names = [n.replace(";", ",").strip() for n in names if n and n.strip()]
    return "; ".join(names) or None


def _year(*candidates) -> int | None:
    for c in candidates:
        m = re.search(r"\b(\d{4})\b", str(c or ""))
        if m:
            return int(m.group(1))
    return None


def _clean(fields: dict) -> dict:
    out = {}
    for k, v in fields.items():
        if k not in LOOKUP_FIELDS or v is None:
            continue
        if isinstance(v, str):
            v = " ".join(re.sub(r"<[^>]+>", "", v).split())  # Crossref titles may carry JATS tags
            if not v:
                continue
        out[k] = v
    if "doi" in out:
        try:
            out["doi"] = gateway.normalize_doi(out["doi"])
        except gateway.GatewayError:
            del out["doi"]
    return out


# ------------------------------------------------------------------ services

def crossref_doi(doi: str) -> Candidate:
    url = f"{base_url('crossref')}/works/{urllib.parse.quote(doi, safe='/')}"
    m = _get_json(url).get("message") or {}
    authors = []
    for a in m.get("author") or []:
        if a.get("family"):
            authors.append(a["family"] + (f", {a['given']}" if a.get("given") else ""))
        elif a.get("name"):
            authors.append("{" + a["name"] + "}")
    issued = None
    for key in ("issued", "published-print", "published-online", "created"):
        parts = (m.get(key) or {}).get("date-parts") or [[None]]
        if parts and parts[0] and parts[0][0]:
            issued = parts[0][0]
            break
    first = lambda xs: (xs or [None])[0]  # noqa: E731
    return Candidate("crossref", _clean({
        "title": first(m.get("title")), "authors": _authors(authors), "year": issued,
        "doi": m.get("DOI"), "url": m.get("URL"), "container": first(m.get("container-title")),
        "publisher": m.get("publisher"), "volume": m.get("volume"), "issue": m.get("issue"),
        "page_range": m.get("page"), "csl_type": CROSSREF_TYPES.get(m.get("type"))}), url)


def _openalex_work(w: dict, url: str) -> Candidate:
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    bib = w.get("biblio") or {}
    pages = bib.get("first_page")
    if pages and bib.get("last_page") and bib["last_page"] != pages:
        pages = f"{pages}-{bib['last_page']}"
    pmid = ((w.get("ids") or {}).get("pmid") or "").rstrip("/").rsplit("/", 1)[-1] or None
    authors = [_family_given((a.get("author") or {}).get("display_name") or "")
               for a in w.get("authorships") or []]
    return Candidate("openalex", _clean({
        "title": w.get("title") or w.get("display_name"), "authors": _authors(authors),
        "year": w.get("publication_year"), "doi": w.get("doi"), "pmid": pmid,
        "url": loc.get("landing_page_url") or w.get("doi"), "container": src.get("display_name"),
        "publisher": src.get("host_organization_name"), "volume": bib.get("volume"),
        "issue": bib.get("issue"), "page_range": pages, "csl_type": OPENALEX_TYPES.get(w.get("type"))}),
        url, {"openalex_id": w.get("id"), "cited_by_count": w.get("cited_by_count")})


def openalex_doi(doi: str) -> Candidate:
    url = f"{base_url('openalex')}/works/doi:{urllib.parse.quote(doi, safe='/')}"
    return _openalex_work(_get_json(url), url)


def openalex_title(title: str, n: int = 5) -> list[Candidate]:
    # commas separate OpenAlex filters, so they (and other punctuation) become spaces
    q = " ".join(re.sub(r"[^\w\s'-]", " ", title).split())
    if not q:
        raise LookupFailed("the title has no searchable words")
    url = f"{base_url('openalex')}/works?filter={_q('title.search:' + q)}&per-page={n}"
    results = _get_json(url).get("results") or []
    return [_openalex_work(w, url) for w in results]


def pubmed_pmid(pmid: str) -> Candidate:
    params = {"db": "pubmed", "id": pmid, "retmode": "json", "tool": "synoptic"}
    contact = os.environ.get("SYNOPTIC_CONTACT", "").strip()
    if contact:
        params["email"] = contact
    url = f"{base_url('pubmed')}/esummary.fcgi?{urllib.parse.urlencode(params)}"
    data = _get_json(url).get("result") or {}
    r = data.get(str(pmid))
    if not r or r.get("error"):
        raise LookupFailed(f"PubMed has no record for PMID {pmid}")
    authors = []
    for a in r.get("authors") or []:
        if a.get("authtype", "Author") != "Author" or not a.get("name"):
            continue
        family, _, initials = a["name"].rpartition(" ")
        authors.append(f"{family}, {initials}" if family else a["name"])
    doi = next((i.get("value") for i in r.get("articleids") or [] if i.get("idtype") == "doi"), None)
    types = [t.lower() for t in r.get("pubtype") or []]
    return Candidate("pubmed", _clean({
        "title": (r.get("title") or "").rstrip("."), "authors": _authors(authors),
        "year": _year(r.get("pubdate"), r.get("epubdate"), r.get("sortpubdate")), "doi": doi,
        "pmid": str(pmid), "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        "container": r.get("fulljournalname") or r.get("source"), "volume": r.get("volume"),
        "issue": r.get("issue"), "page_range": r.get("pages"),
        "csl_type": "review" if "review" in types else "article-journal"}), url)


# ------------------------------------------------------------------ public API

def plan(kind: str, value: str, source: str | None = None) -> Plan:
    """Validate the request and say what would be sent where. Sends nothing."""
    if kind not in KINDS:
        raise gateway.GatewayError(f"lookup by {kind!r} is not supported; use one of {', '.join(KINDS)}")
    value = (value or "").strip()
    if kind == "doi":
        value = gateway.normalize_doi(value)
        if source in (None, "crossref"):
            return Plan(kind, value, ["crossref"] + (["openalex"] if source is None else []))
        if source != "openalex":
            raise gateway.GatewayError("a DOI is looked up at crossref or openalex")
        return Plan(kind, value, ["openalex"])
    if kind == "pmid":
        if not re.fullmatch(r"\d{1,9}", value):
            raise gateway.GatewayError(f"a PMID is digits only (got {value!r})")
        if source not in (None, "pubmed"):
            raise gateway.GatewayError("a PMID is looked up at pubmed")
        return Plan(kind, value, ["pubmed"])
    if len(value) < 4:
        raise gateway.GatewayError("give at least a few words of the title")
    if source not in (None, "openalex"):
        raise gateway.GatewayError("a title is searched at openalex")
    return Plan(kind, value, ["openalex"])


def run(p: Plan) -> list[Candidate]:
    """Send the planned request. Returns candidates (one for an identifier, several for a title)."""
    if p.kind == "title":
        found = openalex_title(p.value)
        if not found:
            raise LookupFailed("OpenAlex found no work with that title")
        return found
    errors = []
    for s in p.sources:
        fn = {"crossref": crossref_doi, "openalex": openalex_doi, "pubmed": pubmed_pmid}[s]
        try:
            return [fn(p.value)]
        except LookupFailed as e:
            errors.append(f"{s}: {e}")
    raise LookupFailed("; ".join(errors))


def diff(doc: sqlite3.Row, fields: dict, *, only: list[str] | None = None, fill_only: bool = False) -> dict:
    """{field: [stored, proposed]} for the proposed values that would change something."""
    if only:
        unknown = set(only) - set(LOOKUP_FIELDS)
        if unknown:
            raise gateway.GatewayError(f"unknown field(s) {', '.join(sorted(unknown))}; "
                                       f"known: {', '.join(LOOKUP_FIELDS)}")
    out = {}
    for f in LOOKUP_FIELDS:
        if f not in fields or (only and f not in only):
            continue
        old, new = doc[f], fields[f]
        if fill_only and old not in (None, ""):
            continue
        if old is None or str(old) != str(new):
            out[f] = [old, new]
    return out


def apply(conn: sqlite3.Connection, doc_id: int, changes: dict, source: str, actor: str | None = None) -> dict:
    """Write a reviewed diff through the gateway; the audit log records the source."""
    return gateway.set_document_meta(conn, doc_id, {f: v[1] for f, v in changes.items()},
                                     source=source, actor=actor)
