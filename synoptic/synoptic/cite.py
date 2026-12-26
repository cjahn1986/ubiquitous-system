"""Citations: author parsing, stable citation keys, BibTeX and CSL-JSON (BRIEF.md section 12).

Read-only. Keys are computed over the whole library so they do not change with the export subset.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata

STOPWORDS = {"a", "an", "the", "of", "on", "in", "and", "to", "for", "with", "at", "by", "from", "de",
             "la", "le", "les", "der", "die", "das", "von", "und", "el", "los", "las", "il", "lo", "du"}

BIBTEX_TYPES = {"article-journal": "article", "article": "article", "article-magazine": "article",
                "article-newspaper": "article", "book": "book", "chapter": "incollection",
                "paper-conference": "inproceedings", "thesis": "phdthesis", "report": "techreport",
                "manuscript": "unpublished", "personal_communication": "misc", "webpage": "misc",
                "post-weblog": "misc", "dataset": "misc"}  # classic BibTeX types only, for compatibility


# ------------------------------------------------------------------ authors

def _split_names(text: str) -> list[str]:
    """Split on ';' (or, without one, on ' and ' / '&'), never inside {braces}."""
    groups: list[str] = []

    def mask(m):
        groups.append(m.group(0))
        return f"\x00{len(groups) - 1}\x00"

    masked = re.sub(r"\{[^{}]*\}", mask, text)
    pattern = r"\s*;\s*" if ";" in masked else r"\s+and\s+|\s*&\s*"
    return [re.sub(r"\x00(\d+)\x00", lambda m: groups[int(m.group(1))], part) for part in re.split(pattern, masked)]


def parse_authors(text: str | None) -> list[dict]:
    """'Family, Given; Family, Given' -> [{'family','given'}]. A single word or {Braced Name} is literal.
    Also accepts ' and ' / ' & ' separators and 'Given Family' order."""
    if not text or not text.strip():
        return []
    parts = _split_names(text.strip())
    out = []
    for p in parts:
        p = p.strip().strip(",")
        if not p:
            continue
        if p.startswith("{") and p.endswith("}"):
            out.append({"literal": p[1:-1].strip()})
        elif "," in p:
            fam, giv = p.split(",", 1)
            out.append({"family": fam.strip(), "given": giv.strip()} if giv.strip() else {"literal": fam.strip()})
        elif " " in p:
            *giv, fam = p.split()
            out.append({"family": fam, "given": " ".join(giv)})
        else:
            out.append({"literal": p})
    return out


def _ascii_word(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _name_key(a: dict) -> str:
    return a.get("family") or a.get("literal") or ""


# ----------------------------------------------------------------- citekeys

def base_key(doc) -> str:
    authors = parse_authors(doc["authors"])
    who = _ascii_word(_name_key(authors[0]).split()[-1]) if authors and _name_key(authors[0]) else ""
    words = [w for w in (_ascii_word(x) for x in re.split(r"\s+", doc["title"] or "")) if w and w not in STOPWORDS]
    first = words[0] if words else "untitled"
    year = str(doc["year"]) if doc["year"] is not None else "nd"
    key = (who or first) + year + (first if who else "")
    return key if key[:1].isalpha() else "doc" + key


def citekeys(conn: sqlite3.Connection) -> dict[int, str]:
    """{document_id: key} for the whole library. Explicit keys win; generated keys get a/b/c suffixes."""
    docs = conn.execute("SELECT id, title, authors, year, citekey FROM documents ORDER BY id").fetchall()
    taken = {d["citekey"] for d in docs if d["citekey"]}
    out: dict[int, str] = {}
    for d in docs:
        if d["citekey"]:
            out[d["id"]] = d["citekey"]
    groups: dict[str, list[int]] = {}
    for d in docs:
        if not d["citekey"]:
            groups.setdefault(base_key(d), []).append(d["id"])
    for base, ids in groups.items():
        if len(ids) == 1 and base not in taken:
            out[ids[0]] = base
            continue
        n = 0
        for i in ids:
            while True:
                suffix = ""
                k = n
                while True:  # a..z, aa..az, ...
                    suffix = chr(97 + k % 26) + suffix
                    k = k // 26 - 1
                    if k < 0:
                        break
                n += 1
                if base + suffix not in taken:
                    break
            out[i] = base + suffix
            taken.add(base + suffix)
    return out


# ------------------------------------------------------------------ selection

def select_docs(conn: sqlite3.Connection, *, question: int | None = None, docs: list[int] | None = None,
                include_notes: bool = False) -> list[sqlite3.Row]:
    if question is not None:
        rows = conn.execute("""SELECT DISTINCT d.* FROM documents d JOIN claims c ON c.document_id = d.id
                               JOIN question_claims qc ON qc.claim_id = c.id
                               WHERE qc.question_id = ? AND qc.status = 'included' ORDER BY d.id""",
                            (question,)).fetchall()
    elif docs:
        marks = ",".join("?" * len(docs))
        rows = conn.execute(f"SELECT * FROM documents WHERE id IN ({marks}) ORDER BY id", docs).fetchall()
    else:
        rows = conn.execute("SELECT * FROM documents ORDER BY id").fetchall()
    return [r for r in rows if include_notes or r["kind"] != "note"]


# --------------------------------------------------------------------- BibTeX

_BIB_ESC = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$",
            "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def bib_escape(s: str) -> str:
    return "".join(_BIB_ESC.get(ch, ch) for ch in str(s))


def _bib_name(a: dict) -> str:
    if "literal" in a:
        return "{" + bib_escape(a["literal"]) + "}"
    return bib_escape(a["family"]) + (", " + bib_escape(a["given"]) if a.get("given") else "")


def bibtex_entry(doc, key: str) -> str:
    etype = "unpublished" if doc["kind"] == "note" and not doc["csl_type"] else BIBTEX_TYPES.get(doc["csl_type"], "misc")
    fields: list[tuple[str, str]] = [("title", "{" + bib_escape(doc["title"]) + "}")]
    authors = parse_authors(doc["authors"])
    if authors:
        fields.append(("author", " and ".join(_bib_name(a) for a in authors)))
    if doc["year"] is not None:
        fields.append(("year", str(doc["year"])))
    if doc["container"]:
        name = {"article": "journal", "incollection": "booktitle", "inproceedings": "booktitle"}.get(etype)
        fields.append((name or "howpublished", bib_escape(doc["container"])))
    for f, col in (("publisher", "publisher"), ("volume", "volume"), ("number", "issue")):
        if doc[col]:
            fields.append((f, bib_escape(doc[col])))
    if doc["page_range"]:
        fields.append(("pages", bib_escape(doc["page_range"].replace("-", "--").replace("----", "--"))))
    # DOI and URL are verbatim fields (biblatex, Zotero exports): not escaped. The gateway refuses
    # braces and backslashes in them, so they cannot break the entry.
    if doc["doi"]:
        fields.append(("doi", doc["doi"]))
    if doc["url"]:
        fields.append(("url", doc["url"]))
    if doc["pmid"]:
        fields.append(("pmid", doc["pmid"]))
    note = f"Synoptic document {doc['id']}" + (" (research note)" if doc["kind"] == "note" else "")
    fields.append(("note", note))
    body = ",\n".join(f"  {k:<9} = {{{v}}}" for k, v in fields)
    return f"@{etype}{{{key},\n{body}\n}}"


def bibtex(conn: sqlite3.Connection, docs: list[sqlite3.Row]) -> str:
    keys = citekeys(conn)
    head = "% BibTeX exported by Synoptic — keys are stable; set your own with `syn doc set DOC --citekey KEY`\n"
    return head + "\n\n".join(bibtex_entry(d, keys[d["id"]]) for d in docs) + ("\n" if docs else "")


def parse_bibtex_keys(text: str) -> list[tuple[str, str]]:
    """Minimal parser used by tests and `syn check`: [(type, key)]; raises if an entry's braces don't balance."""
    out = []
    for m in re.finditer(r"@(\w+)\{([^,\s]+),", text):
        depth = 0
        for i in range(m.end() - len(m.group(2)) - 2, len(text)):  # from the entry's opening brace
            ch = text[i]
            if ch in "{}" and text[i - 1] == "\\":
                continue
            depth += {"{": 1, "}": -1}.get(ch, 0)
            if depth == 0:
                break
        if depth != 0:
            raise ValueError(f"unbalanced braces in entry {m.group(2)}")
        if any(k == m.group(2) for _t, k in out):
            raise ValueError(f"duplicate key {m.group(2)}")
        out.append((m.group(1), m.group(2)))
    return out


# ------------------------------------------------------------------- CSL-JSON

def csl_item(doc, key: str) -> dict:
    item: dict = {"id": key, "type": doc["csl_type"] or ("manuscript" if doc["kind"] == "note" else "document"),
                  "title": doc["title"]}
    authors = parse_authors(doc["authors"])
    if authors:
        item["author"] = authors
    if doc["year"] is not None:
        item["issued"] = {"date-parts": [[doc["year"]]]}
    for k, col in (("container-title", "container"), ("publisher", "publisher"), ("volume", "volume"),
                   ("issue", "issue"), ("page", "page_range"), ("DOI", "doi"), ("URL", "url"), ("PMID", "pmid")):
        if doc[col]:
            item[k] = doc[col]
    item["note"] = f"Synoptic document {doc['id']}; sha256 {doc['sha256'][:16]}…"
    return item


def csl_json(conn: sqlite3.Connection, docs: list[sqlite3.Row]) -> str:
    keys = citekeys(conn)
    return json.dumps([csl_item(d, keys[d["id"]]) for d in docs], ensure_ascii=False, indent=2) + "\n"


# --------------------------------------------------------- human reference

def _name_short(a: dict) -> str:
    if "literal" in a:
        return a["literal"]
    initials = " ".join(p[0] + "." for p in re.split(r"[\s.]+", a.get("given") or "") if p)
    return f"{a['family']}, {initials}".rstrip(", ")


def reference(doc) -> str:
    """A plain, APA-like one-line reference for reports."""
    authors = parse_authors(doc["authors"])
    if len(authors) > 1:
        who = ", ".join(_name_short(a) for a in authors[:-1]) + " & " + _name_short(authors[-1])
    elif authors:
        who = _name_short(authors[0])
    else:
        who = "Anonymous"
    parts = [f"{who} ({doc['year'] if doc['year'] is not None else 'n.d.'}). {doc['title']}."]
    if doc["container"]:
        vol = f", {doc['volume']}" if doc["volume"] else ""
        iss = f"({doc['issue']})" if doc["issue"] else ""
        pg = f", {doc['page_range']}" if doc["page_range"] else ""
        parts.append(f"{doc['container']}{vol}{iss}{pg}.")
    elif doc["publisher"]:
        parts.append(f"{doc['publisher']}.")
    if doc["doi"]:
        parts.append(f"https://doi.org/{doc['doi']}")
    elif doc["url"]:
        parts.append(doc["url"])
    return " ".join(parts)
