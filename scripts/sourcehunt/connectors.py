"""Connectors: one function per open source. Each returns Records built ONLY from fetched responses.

Directive 1 (oldest first) is built in: every connector whose API can sort by date runs an
oldest-first pass before (or instead of) a relevance pass, and honours --before/--after.

FAMILY says which connectors are NOT independent witnesses of each other (Open Library is part of
the Internet Archive; Zenodo registers its DOIs with DataCite; OpenAlex ingests Crossref).
Corroboration counts distinct families, never raw connector hits.
"""
from __future__ import annotations

import os
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET

from .core import FetchError, Record, Run, year_of

enc = urllib.parse.quote

FAMILY = {"openalex": "doi-graph", "crossref": "doi-graph", "europepmc": "pubmed", "arxiv": "arxiv",
          "datacite": "datacite", "zenodo": "datacite", "doaj": "doaj", "internet_archive": "archive.org",
          "openlibrary": "archive.org", "osti": "osti", "ntrs": "ntrs", "europeana": "europeana",
          "wikisource": "wikimedia", "commons": "wikimedia", "web": "web"}

INFO = {  # shown in the console and the registry
    "openalex": ("OpenAlex", "250M+ scholarly works, citation counts, retraction flags", "1600s-now"),
    "crossref": ("Crossref", "DOI registry for journals and books (Philosophical Transactions from 1665)", "1665-now"),
    "europepmc": ("Europe PMC", "life-science literature incl. MEDLINE back to the 1700s", "1700s-now"),
    "arxiv": ("arXiv", "physics, maths, CS, biology preprints", "1991-now"),
    "datacite": ("DataCite", "DOIs for datasets, software, theses, grey literature", "any"),
    "zenodo": ("Zenodo", "open repository: datasets, software, posters, reports", "any"),
    "doaj": ("DOAJ", "open-access journal articles", "any"),
    "internet_archive": ("Internet Archive", "scanned books, manuscripts, audio, video, images, software", "1400s-now"),
    "openlibrary": ("Open Library", "book editions and first-publication years", "1450s-now"),
    "osti": ("OSTI", "US government research: technical reports, theses, patents", "1940s-now"),
    "ntrs": ("NASA NTRS", "NASA / NACA technical reports, from 1917", "1917-now"),
    "europeana": ("Europeana", "European libraries, archives, museums: texts, images, sound, video (public demo key)", "antiquity-now"),
    "wikisource": ("Wikisource", "transcribed public-domain texts, many with page scans (en + the query's script; "
                   "more via SOURCEHUNT_WIKI_LANGS=en,fr,de,la)", "antiquity-now"),
    "commons": ("Wikimedia Commons", "images, scans, maps, audio, video with source and date fields", "any"),
}

IA_KIND = {"texts": "book", "audio": "audio", "etree": "audio", "movies": "video", "image": "image",
           "data": "dataset", "software": "software", "web": "web"}
OA_KIND = {"article": "article", "book": "book", "book-chapter": "book", "dissertation": "thesis", "dataset": "dataset",
           "preprint": "preprint", "report": "report", "standard": "report", "letter": "article", "review": "article",
           "editorial": "article", "erratum": "article", "paratext": "other", "peer-review": "other"}
CR_KIND = {"journal-article": "article", "book": "book", "book-chapter": "book", "monograph": "book",
           "edited-book": "book", "reference-book": "book", "dissertation": "thesis", "report": "report",
           "dataset": "dataset", "posted-content": "preprint", "proceedings-article": "article", "standard": "report"}
DC_KIND = {"Dataset": "dataset", "Software": "software", "Text": "article", "JournalArticle": "article",
           "Book": "book", "BookChapter": "book", "Dissertation": "thesis", "Report": "report", "Image": "image",
           "Audiovisual": "video", "Sound": "audio", "Preprint": "preprint", "PhysicalObject": "other",
           "Collection": "other", "Model": "dataset", "Event": "other"}
EU_KIND = {"TEXT": "book", "IMAGE": "image", "SOUND": "audio", "VIDEO": "video", "3D": "other"}


def _detag(t):
    """Crossref titles can carry JATS/HTML tags (<i>, <sub>); show plain text."""
    return " ".join(re.sub(r"</?[a-zA-Z][^<>]{0,200}>", " ", str(t or "")).split())


def _first(v, d=""):
    if isinstance(v, list):
        return v[0] if v else d
    return v if v is not None else d


def phrase(q, p):
    """Oldest-first passes use the exact phrase (old junk matching one common word is the main noise)."""
    return f'"{q}"' if p == "oldest" and " " in q.strip() and '"' not in q else q


def _passes(opts):
    """Which passes to run: the oldest-first pass always comes first (directive 1)."""
    return ["oldest", "relevance"] if opts.get("relevance", True) else ["oldest"]


# --------------------------------------------------------------------------------------------
def openalex(run: Run, q: str, o: dict):
    out = []
    flt = []
    if o.get("before"):
        flt.append(f"publication_year:<{int(o['before']) + 1}")
    if o.get("after"):
        flt.append(f"publication_year:>{int(o['after']) - 1}")
    for p in _passes(o):
        url = (f"https://api.openalex.org/works?search={enc(q)}&per-page={o['limit']}&select={OA_SELECT}"
               + ("&sort=publication_year:asc" if p == "oldest" else "") + (f"&filter={','.join(flt)}" if flt else ""))
        f = run.fetch(url, "openalex")
        out += [oa_record(run, f, w) for w in f.json().get("results", [])]
    return out


OA_SELECT = ("id,display_name,publication_year,publication_date,type,cited_by_count,is_retracted,doi,language,"
             "primary_location,authorships,ids,abstract_inverted_index")


def oa_abstract(inv) -> str:
    """OpenAlex ships abstracts as {word: [positions]}; put the words back in order."""
    if not isinstance(inv, dict):
        return ""
    pos = sorted((i, w) for w, ii in inv.items() for i in (ii or []))
    return " ".join(w for _, w in pos)


def oa_record(run: Run, f, w: dict, connector: str = "openalex") -> Record:
    """One OpenAlex work object -> Record (shared by the connector and the citation walker)."""
    loc = w.get("primary_location") or {}
    ids = w.get("ids") or {}
    doi = (w.get("doi") or "").replace("https://doi.org/", "")
    wid = str(w.get("id", "")).rsplit("/", 1)[-1]
    return Record(
        uid="openalex:" + wid, title=w.get("display_name") or "",
        kind=OA_KIND.get(w.get("type"), "other"), year=year_of(w.get("publication_year")), provenance=run.prov(f, connector),
        creators=[a.get("author", {}).get("display_name", "") for a in (w.get("authorships") or [])][:8],
        date=w.get("publication_date") or "", language=w.get("language") or "",
        venue=((loc.get("source") or {}).get("display_name") or ""), url=loc.get("landing_page_url") or (w.get("doi") or ""),
        access_url=loc.get("pdf_url") or "", cited_by=w.get("cited_by_count"), retracted=w.get("is_retracted"),
        snippet=oa_abstract(w.get("abstract_inverted_index"))[:1500],
        identifiers={k: v for k, v in {"doi": doi, "openalex": wid,
                     "pmid": str(ids.get("pmid", "")).rsplit("/", 1)[-1], "mag": ids.get("mag")}.items() if v})


def crossref(run: Run, q: str, o: dict):
    out = []
    flt = []
    if o.get("before"):
        flt.append(f"until-pub-date:{int(o['before'])}-12-31")
    if o.get("after"):
        flt.append(f"from-pub-date:{int(o['after'])}-01-01")
    sel = "DOI,title,issued,type,container-title,author,is-referenced-by-count,URL,update-to,link,publisher"
    for p in _passes(o):
        url = (f"https://api.crossref.org/works?query.bibliographic={enc(q)}&rows={o['limit']}&select={sel}"
               + ("&sort=published&order=asc" if p == "oldest" else "") + (f"&filter={','.join(flt)}" if flt else ""))
        f = run.fetch(url, "crossref")
        for w in f.json().get("message", {}).get("items", []):
            dp = (w.get("issued") or {}).get("date-parts") or [[None]]
            links = [l.get("URL") for l in (w.get("link") or []) if l.get("URL")]
            upd = w.get("update-to") or []
            out.append(Record(
                uid="crossref:" + w.get("DOI", ""), title=_detag(_first(w.get("title"))), kind=CR_KIND.get(w.get("type"), "other"),
                year=year_of(dp[0][0] if dp and dp[0] else None), provenance=run.prov(f, "crossref"),
                creators=[" ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "") for a in (w.get("author") or [])][:8],
                date="-".join(str(x) for x in (dp[0] if dp and dp[0] and dp[0][0] else [])),
                venue=_first(w.get("container-title")) or w.get("publisher", ""), url=w.get("URL") or "",
                access_url=links[0] if links else "", cited_by=w.get("is-referenced-by-count"),
                retracted=True if any("retract" in str(u.get("type", "")).lower() for u in upd) else None,
                identifiers={"doi": w.get("DOI", "")}))
    return out


def europepmc(run: Run, q: str, o: dict):
    out = []
    qq0 = q
    if o.get("before") or o.get("after"):
        qq0 += f" AND PUB_YEAR:[{int(o.get('after') or 1000)} TO {int(o.get('before') or 2100)}]"
    for p in _passes(o):
        qq = qq0.replace(q, phrase(q, p), 1)
        url = (f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={enc(qq)}&format=json&resultType=lite&pageSize={o['limit']}"
               + ("&sort=" + enc("P_PDATE_D asc") if p == "oldest" else ""))
        f = run.fetch(url, "europepmc", timeout=45)
        for w in f.json().get("resultList", {}).get("result", []):
            pt = str(w.get("pubType", "")).lower()
            src, wid = w.get("source", ""), w.get("id", "")
            out.append(Record(
                uid=f"europepmc:{src}:{wid}", title=w.get("title") or "", kind="preprint" if "preprint" in pt else "article",
                year=year_of(w.get("pubYear")), provenance=run.prov(f, "europepmc"), creators=[w.get("authorString", "")][:1],
                date=w.get("firstPublicationDate", ""), venue=w.get("journalTitle", ""),
                url=f"https://europepmc.org/article/{src}/{wid}", cited_by=w.get("citedByCount"),
                identifiers={k: v for k, v in {"pmid": w.get("pmid"), "pmcid": w.get("pmcid"), "doi": w.get("doi")}.items() if v}))
    return out


def arxiv(run: Run, q: str, o: dict):
    out = []
    ns = {"a": "http://www.w3.org/2005/Atom"}
    terms = " AND ".join(f'all:"{t}"' if " " in t else f"all:{t}" for t in [q])
    for p in _passes(o):
        url = (f"https://export.arxiv.org/api/query?search_query={enc(terms)}&max_results={o['limit']}"
               + ("&sortBy=submittedDate&sortOrder=ascending" if p == "oldest" else ""))
        f = run.fetch(url, "arxiv", accept="application/atom+xml", min_gap=3.0)
        root = ET.fromstring(f.body)
        for e in root.findall("a:entry", ns):
            aid = (e.findtext("a:id", "", ns) or "").rsplit("/abs/", 1)[-1]
            title = " ".join((e.findtext("a:title", "", ns) or "").split())
            pub = e.findtext("a:published", "", ns) or ""
            y = year_of(pub)
            if o.get("before") and y and y > int(o["before"]) or o.get("after") and y and y < int(o["after"]):
                continue
            out.append(Record(
                uid="arxiv:" + aid, title=title, kind="preprint", year=y, provenance=run.prov(f, "arxiv"),
                creators=[a.findtext("a:name", "", ns) for a in e.findall("a:author", ns)][:8], date=pub[:10],
                url="https://arxiv.org/abs/" + aid, access_url="https://arxiv.org/pdf/" + aid,
                snippet=" ".join((e.findtext("a:summary", "", ns) or "").split())[:1500], identifiers={"arxiv": aid}))
    return out


def datacite(run: Run, q: str, o: dict):
    out = []
    qq0 = q
    if o.get("before") or o.get("after"):
        qq0 = f"({q}) AND publicationYear:[{int(o.get('after') or 1000)} TO {int(o.get('before') or 2100)}]"
    for p in _passes(o):
        qq = qq0.replace(q, phrase(q, p), 1)
        url = (f"https://api.datacite.org/dois?query={enc(qq)}&page%5Bsize%5D={o['limit']}"
               + ("&sort=publicationYear" if p == "oldest" else ""))
        f = run.fetch(url, "datacite")
        for d in f.json().get("data", []):
            a = d.get("attributes", {})
            t = (a.get("types") or {}).get("resourceTypeGeneral", "")
            out.append(Record(
                uid="datacite:" + a.get("doi", d.get("id", "")), title=_first([x.get("title") for x in a.get("titles") or []]),
                kind=DC_KIND.get(t, "other"), year=year_of(a.get("publicationYear")), provenance=run.prov(f, "datacite"),
                creators=[c.get("name", "") for c in a.get("creators") or []][:8], venue=a.get("publisher") or "",
                url=a.get("url") or ("https://doi.org/" + a.get("doi", "")), cited_by=a.get("citationCount"),
                language=a.get("language") or "", identifiers={"doi": a.get("doi", "")}))
    return out


def zenodo(run: Run, q: str, o: dict):
    out = []
    for p in _passes(o):
        url = f"https://zenodo.org/api/records?q={enc(phrase(q, p))}&size={o['limit']}" + ("&sort=oldest" if p == "oldest" else "")
        f = run.fetch(url, "zenodo")
        for h in f.json().get("hits", {}).get("hits", []):
            m = h.get("metadata", {})
            rt = (m.get("resource_type") or {}).get("type", "")
            y = year_of(m.get("publication_date"))
            if o.get("before") and y and y > int(o["before"]) or o.get("after") and y and y < int(o["after"]):
                continue
            out.append(Record(
                uid=f"zenodo:{h.get('id')}", title=m.get("title") or "",
                kind={"dataset": "dataset", "software": "software", "publication": "article", "image": "image",
                      "video": "video", "poster": "other", "presentation": "other", "lesson": "other"}.get(rt, "other"),
                year=y, provenance=run.prov(f, "zenodo"), creators=[c.get("name", "") for c in m.get("creators") or []][:8],
                date=m.get("publication_date", ""), url=(h.get("links") or {}).get("self_html", "") or f"https://zenodo.org/records/{h.get('id')}",
                identifiers={"doi": h.get("doi") or m.get("doi", ""), "zenodo": str(h.get("id"))}))
    return out


def doaj(run: Run, q: str, o: dict):
    out = []
    url = f"https://doaj.org/api/search/articles/{enc(q)}?pageSize={o['limit']}"
    f = run.fetch(url, "doaj")
    for r in f.json().get("results", []):
        b = r.get("bibjson", {})
        doi = next((i.get("id") for i in b.get("identifier") or [] if i.get("type") == "doi"), "")
        y = year_of(b.get("year"))
        if o.get("before") and y and y > int(o["before"]) or o.get("after") and y and y < int(o["after"]):
            continue
        out.append(Record(
            uid="doaj:" + r.get("id", ""), title=b.get("title") or "", kind="article", year=y, provenance=run.prov(f, "doaj"),
            creators=[a.get("name", "") for a in b.get("author") or []][:8], venue=(b.get("journal") or {}).get("title", ""),
            url=_first([l.get("url") for l in b.get("link") or []]), identifiers={"doi": doi} if doi else {},
            snippet=(b.get("abstract") or "")[:1500]))
    return out


def internet_archive(run: Run, q: str, o: dict):
    out = []
    lo, hi = int(o.get("after") or 1), int(o.get("before") or 2100)
    fl = "".join(f"&fl%5B%5D={x}" for x in ["identifier", "title", "year", "date", "mediatype", "creator", "language",
                                           "downloads", "description", "collection"])
    for p in _passes(o):
        qq = f"({phrase(q, p)}) AND -mediatype:collection" + (f" AND year:[{lo} TO {hi}]" if p == "oldest" or o.get("before") or o.get("after") else "")
        url = (f"https://archive.org/advancedsearch.php?q={enc(qq)}{fl}&rows={o['limit']}&output=json"
               + ("&sort%5B%5D=" + enc("year asc") if p == "oldest" else ""))
        f = run.fetch(url, "internet_archive")
        for d in f.json().get("response", {}).get("docs", []):
            ident = d.get("identifier", "")
            desc = _first(d.get("description"))
            out.append(Record(
                uid="ia:" + ident, title=_first(d.get("title")), kind=IA_KIND.get(d.get("mediatype"), "other"),
                year=year_of(d.get("year") or d.get("date")), provenance=run.prov(f, "internet_archive"),
                creators=[c for c in (d.get("creator") if isinstance(d.get("creator"), list) else [d.get("creator")]) if c][:6],
                date=str(d.get("date") or d.get("year") or ""), language=_first(d.get("language")),
                url="https://archive.org/details/" + ident, access_url="https://archive.org/download/" + ident,
                snippet=str(desc)[:1500], identifiers={"ia": ident},
                scores={"downloads": d.get("downloads")}))
    return out


def openlibrary(run: Run, q: str, o: dict):
    out = []
    fields = "key,title,first_publish_year,author_name,language,edition_count,ia,oclc,isbn,publisher"
    for p in _passes(o):
        url = (f"https://openlibrary.org/search.json?q={enc(q)}&limit={o['limit']}&fields={fields}"
               + ("&sort=old" if p == "oldest" else ""))
        f = run.fetch(url, "openlibrary")
        for d in f.json().get("docs", []):
            y = year_of(d.get("first_publish_year"))
            if o.get("before") and y and y > int(o["before"]) or o.get("after") and y and y < int(o["after"]):
                continue
            key = d.get("key", "")
            ids = {"openlibrary": key.rsplit("/", 1)[-1]}
            if d.get("ia"):
                ids["ia"] = d["ia"][0]
            if d.get("oclc"):
                ids["oclc"] = d["oclc"][0]
            if d.get("isbn"):
                ids["isbn"] = d["isbn"][0]
            out.append(Record(
                uid="openlibrary:" + key.rsplit("/", 1)[-1], title=d.get("title") or "", kind="book", year=y,
                provenance=run.prov(f, "openlibrary"), creators=(d.get("author_name") or [])[:6],
                language=_first(d.get("language")), venue=_first(d.get("publisher")),
                url="https://openlibrary.org" + key, identifiers=ids, scores={"editions": d.get("edition_count")}))
    return out


def osti(run: Run, q: str, o: dict):
    out = []
    for p in _passes(o):
        url = (f"https://www.osti.gov/api/v1/records?q={enc(q)}&rows={o['limit']}"
               + ("&sort=" + enc("publication_date asc") if p == "oldest" else "")
               + (f"&publication_date_start=01/01/{int(o['after'])}" if o.get("after") else "")
               + (f"&publication_date_end=12/31/{int(o['before'])}" if o.get("before") else ""))
        f = run.fetch(url, "osti", accept="application/json")
        for d in f.json():
            pt = str(d.get("product_type", "")).lower()
            kind = ("thesis" if "thesis" in pt else "dataset" if "dataset" in pt else "patent" if "patent" in pt
                    else "article" if "journal" in pt else "software" if "software" in pt else "report")
            links = {l.get("rel"): l.get("href") for l in d.get("links") or []}
            out.append(Record(
                uid="osti:" + str(d.get("osti_id")), title=d.get("title") or "", kind=kind,
                year=year_of(d.get("publication_date")), provenance=run.prov(f, "osti"),
                creators=[a for a in (d.get("authors") or [])][:6] or d.get("research_orgs", [])[:2],
                date=str(d.get("publication_date", ""))[:10], language=d.get("language", ""),
                venue=d.get("journal_name") or "; ".join(d.get("research_orgs") or [])[:120],
                url=links.get("citation", f"https://www.osti.gov/biblio/{d.get('osti_id')}"), access_url=links.get("fulltext", ""),
                identifiers={k: v for k, v in {"osti": str(d.get("osti_id")), "doi": d.get("doi"), "report": d.get("report_number")}.items() if v},
                snippet=(d.get("description") or "")[:1500]))
    return out


def ntrs(run: Run, q: str, o: dict):
    out = []
    url = f"https://ntrs.nasa.gov/api/citations/search?q={enc(q)}&page.size={o['limit']}"
    f = run.fetch(url, "ntrs")
    for d in f.json().get("results", []):
        pubs = d.get("publications") or [{}]
        y = year_of((pubs[0] or {}).get("publicationDate")) or year_of(str(d.get("id", ""))[:4])
        if o.get("before") and y and y > int(o["before"]) or o.get("after") and y and y < int(o["after"]):
            continue
        dl = [x for x in d.get("downloads") or [] if (x.get("links") or {}).get("pdf")]
        out.append(Record(
            uid="ntrs:" + str(d.get("id")), title=d.get("title") or "", kind="report", year=y, provenance=run.prov(f, "ntrs"),
            creators=[((a.get("meta") or {}).get("author") or {}).get("name", "") for a in d.get("authorAffiliations") or []][:6],
            date=str((pubs[0] or {}).get("publicationDate", ""))[:10], venue=d.get("stiTypeDetails", ""),
            url=f"https://ntrs.nasa.gov/citations/{d.get('id')}",
            access_url=("https://ntrs.nasa.gov" + dl[0]["links"]["pdf"]) if dl else "",
            identifiers={"ntrs": str(d.get("id"))}, snippet=(d.get("abstract") or "")[:1500]))
    return out


def europeana(run: Run, q: str, o: dict):
    """Uses Europeana's published public demo key (api2demo). Results are cultural-heritage objects."""
    out = []
    lo, hi = int(o.get("after") or -3000), int(o.get("before") or 2100)
    for p in _passes(o):
        url = (f"https://api.europeana.eu/record/v2/search.json?query={enc(q)}&wskey=api2demo&rows={o['limit']}&profile=standard"
               + (f"&qf={enc(f'YEAR:[{max(lo, 1)} TO {hi}]')}" if p == "oldest" or o.get("before") or o.get("after") else ""))
        f = run.fetch(url, "europeana")
        items = f.json().get("items", [])
        if p == "oldest":
            items = sorted(items, key=lambda d: year_of(_first(d.get("year"))) or 9999)
        for d in items:
            out.append(Record(
                uid="europeana:" + d.get("id", ""), title=_first(d.get("title")), kind=EU_KIND.get(d.get("type"), "other"),
                year=year_of(_first(d.get("year"))), provenance=run.prov(f, "europeana"),
                creators=(d.get("dcCreator") or [])[:6], language=_first(d.get("dcLanguage")) if _first(d.get("dcLanguage")) != "und" else "",
                venue=_first(d.get("dataProvider")), url=d.get("guid", ""), access_url=_first(d.get("edmIsShownBy")),
                identifiers={"europeana": d.get("id", "")}, snippet=_first(d.get("dcDescription"))[:1500] if d.get("dcDescription") else ""))
    return out


# ---- Wikimedia (Wikisource, Commons) ------------------------------------------------------------
SCRIPT_LANG = [(r"[\u0370-\u03ff\u1f00-\u1fff]", "el"), (r"[\u0400-\u04ff]", "ru"), (r"[\u0590-\u05ff]", "he"),
               (r"[\u0600-\u06ff]", "ar"), (r"[\u3040-\u30ff]", "ja"), (r"[\u4e00-\u9fff]", "zh")]
TAGS = re.compile(r"<[^>]+>")
YEAR_IN_TITLE = re.compile(r"(?<!\d)(1\d{3}|20[0-2]\d)(?!\d)")


def _plain(s) -> str:
    import html
    return " ".join(html.unescape(TAGS.sub(" ", str(s or ""))).split())


def wiki_langs(q: str) -> list[str]:
    langs = [x.strip() for x in os.environ.get("SOURCEHUNT_WIKI_LANGS", "en").split(",") if x.strip()]
    for pat, lang in SCRIPT_LANG:
        if re.search(pat, q) and lang not in langs:
            langs.insert(0, lang)
    return langs[:6]


def _mw(run: Run, url: str, connector: str):
    """MediaWiki API call. Wikimedia answers 'too busy' / rate limits inside a 200 response: back off once."""
    for attempt in range(2):
        f = run.fetch(url, connector, min_gap=2.0, tries=4)
        j = f.json()
        err = j.get("error") if isinstance(j, dict) else None
        if not err:
            return f, j
        code = str(err.get("code", ""))
        run.emit("retry", connector=connector, status=code, url=url)
        if attempt == 0 and any(k in code for k in ("busy", "ratelimit", "maxlag", "toomany")):
            time.sleep(4)
            continue
        raise FetchError(f"Wikimedia API error {code}: {str(err.get('info', ''))[:120]}")
    raise FetchError("Wikimedia API kept refusing")


def wikisource(run: Run, q: str, o: dict):
    """Transcribed texts. Search has no date sort; the year is taken only from the page title when
    the title carries one (e.g. '1911 Encyclopaedia Britannica/Combustion'), so it is in the response."""
    out = []
    for lang in wiki_langs(q):
        for p in _passes(o):
            url = (f"https://{lang}.wikisource.org/w/api.php?action=query&list=search&srsearch={enc(phrase(q, p))}"
                   f"&srlimit={o['limit']}&srprop=snippet%7Ctimestamp&format=json")
            f, j = _mw(run, url, "wikisource")
            for h in (j.get("query") or {}).get("search", []):
                title = h.get("title", "")
                ym = YEAR_IN_TITLE.search(title)
                y = year_of(ym.group(1)) if ym else None
                if y and (o.get("before") and y > int(o["before"]) or o.get("after") and y < int(o["after"])):
                    continue
                root = title.split("/")[0]
                out.append(Record(
                    uid=f"wikisource:{lang}:{h.get('pageid')}", title=title, kind="article" if "/" in title else "book",
                    year=y, provenance=run.prov(f, "wikisource"), language=lang, venue=root if "/" in title else "",
                    date=f"year from title: {y}" if y else "",
                    url=f"https://{lang}.wikisource.org/wiki/" + enc(title.replace(" ", "_")),
                    snippet=_plain(h.get("snippet"))[:1500], identifiers={"wikisource": f"{lang}:{title}"}))
    return out


def commons(run: Run, q: str, o: dict):
    """Media files with their 'date' field (DateTimeOriginal). Commons is a host, not the original holder:
    the media-archivist follows each file's Source field to the institution that holds the object."""
    out = []
    for p in _passes(o)[:1]:   # one search: Commons cannot sort by date, so a second pass adds nothing
        url = ("https://commons.wikimedia.org/w/api.php?action=query&generator=search&gsrnamespace=6"
               f"&gsrsearch={enc(phrase(q, 'oldest'))}&gsrlimit={min(o['limit'] * 2, 50)}&prop=imageinfo"
               "&iiprop=url%7Cmime%7Cextmetadata&iiextmetadatafilter=DateTimeOriginal%7CArtist%7CImageDescription"
               "%7CLicenseShortName%7CCredit&format=json")
        f, j = _mw(run, url, "commons")
        for pg in ((j.get("query") or {}).get("pages") or {}).values():
            ii = (pg.get("imageinfo") or [{}])[0]
            md = ii.get("extmetadata") or {}
            val = lambda k: _plain((md.get(k) or {}).get("value", ""))
            name = pg.get("title", "")
            title = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name.split(":", 1)[-1]).replace("_", " ")
            mime = ii.get("mime", "")
            kind = ("audio" if mime.startswith("audio") else "video" if mime.startswith("video") else
                    "book" if mime in ("application/pdf", "image/vnd.djvu") else "image")
            if kind == "image" and re.search(r"\b(map|carte|karte|mapa)\b", title, re.I):
                kind = "map"
            y = year_of(val("DateTimeOriginal"))
            if y and (o.get("before") and y > int(o["before"]) or o.get("after") and y < int(o["after"])):
                continue
            out.append(Record(
                uid=f"commons:{pg.get('pageid')}", title=title, kind=kind, year=y, provenance=run.prov(f, "commons"),
                creators=[val("Artist")[:200]] if val("Artist") else [], date=val("DateTimeOriginal")[:80],
                url=ii.get("descriptionurl") or "", access_url=ii.get("url") or "",
                snippet=(val("ImageDescription") + (f" | Credit: {val('Credit')}" if val("Credit") else "")
                         + (f" | Licence: {val('LicenseShortName')}" if val("LicenseShortName") else ""))[:1500],
                identifiers={"commons": name}))
    out.sort(key=lambda r: (r.year is None, r.year or 0))
    return out[: o["limit"]]


CONNECTORS = {"openalex": openalex, "crossref": crossref, "europepmc": europepmc, "arxiv": arxiv,
              "datacite": datacite, "zenodo": zenodo, "doaj": doaj, "internet_archive": internet_archive,
              "openlibrary": openlibrary, "osti": osti, "ntrs": ntrs, "europeana": europeana,
              "wikisource": wikisource, "commons": commons}
DEFAULT = list(CONNECTORS)


def run_connector(name: str, run: Run, q: str, opts: dict):
    run.emit("connector_start", connector=name, query=q)
    n_ok = n_rej = 0
    err = ""
    try:
        recs = CONNECTORS[name](run, q, opts)
        for r in recs:
            if run.add_record(r):
                n_ok += 1
            else:
                n_rej += 1
    except FetchError as e:
        err = str(e)
    except Exception as e:  # a parser surprise must never take the whole hunt down
        err = f"{type(e).__name__}: {str(e)[:160]}"
    run.emit("connector_done", connector=name, query=q, records=n_ok, rejected=n_rej, error=err)
    return n_ok, err
