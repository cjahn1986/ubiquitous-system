"""The gateway: the ONLY code path that writes to the Synoptic database.

Every function validates its input against the Synoptic Research Protocol, performs its
writes and appends to ``audit_log`` inside a single transaction: either all of it happens
or none of it does.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import sqlite3
import unicodedata
from typing import Iterable, Sequence

from .db import CLAIM_KINDS, DOC_KINDS, ENTITY_TYPES, GRADES, PAGE_METHODS, ROLES, STANCES

MIN_QUOTE_CHARS = 8


class GatewayError(ValueError):
    """Input rejected by the protocol."""


def resolve_actor(actor: str | None = None) -> str:
    if actor:
        return actor
    env = os.environ.get("SYNOPTIC_ACTOR")
    if env:
        return env
    try:
        return getpass.getuser()
    except Exception:
        return "unknown"


def _audit(conn: sqlite3.Connection, actor: str, action: str, table: str | None,
           target_id: int | None, payload: dict) -> None:
    conn.execute(
        "INSERT INTO audit_log(actor, action, target_table, target_id, payload) VALUES (?,?,?,?,?)",
        (actor, action, table, target_id, json.dumps(payload, ensure_ascii=False, sort_keys=True)))


def _choice(value: str, allowed: Sequence[str], what: str) -> str:
    if value not in allowed:
        raise GatewayError(f"{what} must be one of {', '.join(allowed)} (got {value!r})")
    return value


# ------------------------------------------------------------------ quote check

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_QUOTES = {ord("‘"): "'", ord("’"): "'", ord("‚"): "'", ord("‛"): "'",
           ord("“"): '"', ord("”"): '"', ord("„"): '"', ord("‟"): '"',
           ord("«"): '"', ord("»"): '"', ord("­"): None}


def normalize(text: str) -> str:
    """Normalize for quote matching: Unicode compatibility forms (ligatures), typographic
    quotes and dashes, line-break hyphenation, case and whitespace."""
    t = unicodedata.normalize("NFKC", text)
    t = t.translate(_DASHES).translate(_QUOTES)
    t = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", t)  # hyphen-\nation -> hyphenation
    t = re.sub(r"\s+", " ", t)
    return t.strip().casefold()


def quote_on_page(quote: str, page_text: str) -> bool:
    q = normalize(quote)
    p = normalize(page_text)
    if q in p:
        return True
    # A quote typed without the hyphen that a line break split ("cross-\nroads" vs "crossroads")
    # is covered above; also accept the source's own "cross- roads" style joins.
    return q.replace("- ", "") in p.replace("- ", "")


# ------------------------------------------------------------------- documents

def add_document(conn: sqlite3.Connection, *, sha256: str, title: str, authors: str | None,
                 year: int | None, kind: str, original_name: str | None, stored_path: str | None,
                 notes: str | None, pages: Iterable[tuple[str, str, float | None]],
                 actor: str | None = None) -> int:
    actor = resolve_actor(actor)
    _choice(kind, DOC_KINDS, "document kind")
    if not title or not title.strip():
        raise GatewayError("document title is required")
    if year is not None and not (-5000 <= int(year) <= 3000):
        raise GatewayError(f"implausible year {year}")
    pages = list(pages)
    for text, method, _ in pages:
        _choice(method, PAGE_METHODS, "page method")
    with conn:
        cur = conn.execute(
            "INSERT INTO documents(sha256, title, authors, year, kind, original_name, stored_path, pages, notes)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (sha256, title.strip(), authors, year, kind, original_name, stored_path, len(pages), notes))
        doc_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO pages(document_id, page_no, text, method, ocr_confidence) VALUES (?,?,?,?,?)",
            [(doc_id, i + 1, text, method, conf) for i, (text, method, conf) in enumerate(pages)])
        _audit(conn, actor, "document.add", "documents", doc_id, {
            "title": title.strip(), "sha256": sha256, "kind": kind, "pages": len(pages),
            "ocr_pages": sum(1 for _, m, _ in pages if m == "ocr"), "original_name": original_name})
    return doc_id


# -------------------------------------------------------------------- entities

def find_entity(conn: sqlite3.Connection, name: str, type_: str | None = None) -> sqlite3.Row | None:
    """Find an entity by name or alias (case-insensitive), optionally restricted to a type."""
    sql = ("SELECT e.* FROM entities e WHERE e.name = ? COLLATE NOCASE {t} "
           "UNION SELECT e.* FROM entities e JOIN entity_aliases a ON a.entity_id = e.id "
           "WHERE a.alias = ? COLLATE NOCASE {t}")
    if type_:
        rows = conn.execute(sql.format(t="AND e.type = ?"), (name, type_, name, type_)).fetchall()
    else:
        rows = conn.execute(sql.format(t=""), (name, name)).fetchall()
    if len(rows) > 1 and not type_:
        types = ", ".join(sorted({r["type"] for r in rows}))
        raise GatewayError(f"entity {name!r} is ambiguous ({types}); give NAME:TYPE")
    return rows[0] if rows else None


def add_entity(conn: sqlite3.Connection, name: str, type_: str, *, description: str | None = None,
               aliases: Iterable[str] = (), actor: str | None = None) -> int:
    actor = resolve_actor(actor)
    name = (name or "").strip()
    if not name:
        raise GatewayError("entity name is required")
    _choice(type_, ENTITY_TYPES, "entity type")
    if find_entity(conn, name, type_):
        raise GatewayError(f"entity {name!r} ({type_}) already exists")
    aliases = sorted({a.strip() for a in aliases if a and a.strip() and a.strip().casefold() != name.casefold()})
    with conn:
        cur = conn.execute("INSERT INTO entities(name, type, description) VALUES (?,?,?)",
                           (name, type_, description))
        eid = cur.lastrowid
        conn.executemany("INSERT INTO entity_aliases(entity_id, alias) VALUES (?,?)",
                         [(eid, a) for a in aliases])
        _audit(conn, actor, "entity.add", "entities", eid,
               {"name": name, "type": type_, "description": description, "aliases": aliases})
    return eid


def add_alias(conn: sqlite3.Connection, entity_id: int, alias: str, actor: str | None = None) -> None:
    actor = resolve_actor(actor)
    alias = (alias or "").strip()
    if not alias:
        raise GatewayError("alias is required")
    if not conn.execute("SELECT 1 FROM entities WHERE id = ?", (entity_id,)).fetchone():
        raise GatewayError(f"no entity {entity_id}")
    with conn:
        conn.execute("INSERT OR IGNORE INTO entity_aliases(entity_id, alias) VALUES (?,?)", (entity_id, alias))
        _audit(conn, actor, "entity.alias", "entities", entity_id, {"alias": alias})


def _resolve_entity_ref(conn, ref: tuple[str, str | None, str], actor: str) -> tuple[int, str, bool]:
    """(name, type|None, role) -> (entity_id, role, created?). Creates the entity if a type is given."""
    name, type_, role = ref
    _choice(role, ROLES, "entity role")
    row = find_entity(conn, name, type_)
    if row:
        return row["id"], role, False
    if not type_:
        raise GatewayError(f"unknown entity {name!r}: give a type (NAME:TYPE) to create it")
    _choice(type_, ENTITY_TYPES, "entity type")
    cur = conn.execute("INSERT INTO entities(name, type) VALUES (?,?)", (name.strip(), type_))
    _audit(conn, actor, "entity.add", "entities", cur.lastrowid, {"name": name.strip(), "type": type_,
                                                                   "via": "claim"})
    return cur.lastrowid, role, True


def parse_entity_ref(spec: str) -> tuple[str, str | None, str]:
    """'NAME', 'NAME:TYPE' or 'NAME:TYPE:ROLE' -> (name, type, role). Type may be empty: 'NAME::ROLE'."""
    parts = [p.strip() for p in spec.split(":")]
    if len(parts) > 3 or not parts[0]:
        raise GatewayError(f"bad entity spec {spec!r}; use NAME[:TYPE[:ROLE]]")
    name = parts[0]
    type_ = parts[1] if len(parts) > 1 and parts[1] else None
    role = parts[2] if len(parts) > 2 and parts[2] else "mentioned"
    return name, type_, role


# ---------------------------------------------------------------------- claims

def add_claim(conn: sqlite3.Connection, *, statement: str, kind: str, grade: str, document_id: int,
              page_no: int, quote: str, entities: Iterable[tuple[str, str | None, str]] = (),
              actor: str | None = None) -> int:
    """Add an anchored claim. The quote must appear verbatim (normalized) on the cited page."""
    actor = resolve_actor(actor)
    statement = (statement or "").strip()
    quote = (quote or "").strip()
    if not statement:
        raise GatewayError("claim statement is required")
    _choice(kind, CLAIM_KINDS, "claim kind")
    _choice((grade or "").upper(), GRADES, "evidence grade")
    grade = grade.upper()
    if len(normalize(quote)) < MIN_QUOTE_CHARS:
        raise GatewayError(f"quote is too short to anchor a claim (minimum {MIN_QUOTE_CHARS} characters)")
    page = conn.execute("SELECT text FROM pages WHERE document_id = ? AND page_no = ?",
                        (document_id, page_no)).fetchone()
    if page is None:
        if not conn.execute("SELECT 1 FROM documents WHERE id = ?", (document_id,)).fetchone():
            raise GatewayError(f"no document {document_id} in the library")
        raise GatewayError(f"document {document_id} has no page {page_no}")
    if not quote_on_page(quote, page["text"]):
        raise GatewayError(
            f"quote not found on document {document_id}, page {page_no}. Anchors must be verbatim: "
            f"copy the words from `syn show {document_id} --page {page_no}`.")
    entities = list(entities)
    with conn:
        cur = conn.execute(
            "INSERT INTO claims(statement, kind, grade, document_id, page_no, quote, created_by)"
            " VALUES (?,?,?,?,?,?,?)", (statement, kind, grade, document_id, page_no, quote, actor))
        cid = cur.lastrowid
        linked = []
        for ref in entities:
            eid, role, _ = _resolve_entity_ref(conn, ref, actor)
            conn.execute("INSERT OR IGNORE INTO claim_entities(claim_id, entity_id, role) VALUES (?,?,?)",
                         (cid, eid, role))
            linked.append({"entity_id": eid, "role": role})
        _audit(conn, actor, "claim.add", "claims", cid, {
            "statement": statement, "kind": kind, "grade": grade, "document_id": document_id,
            "page_no": page_no, "quote": quote, "entities": linked})
    return cid


def _active_claim(conn, claim_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
    if row is None:
        raise GatewayError(f"no claim {claim_id}")
    return row


def link_claims(conn: sqlite3.Connection, from_claim: int, to_claim: int, stance: str,
                note: str | None = None, actor: str | None = None) -> int:
    actor = resolve_actor(actor)
    _choice(stance, STANCES, "stance")
    if from_claim == to_claim:
        raise GatewayError("a claim cannot be linked to itself")
    _active_claim(conn, from_claim)
    _active_claim(conn, to_claim)
    if conn.execute("SELECT 1 FROM claim_links WHERE from_claim=? AND to_claim=? AND stance=?",
                    (from_claim, to_claim, stance)).fetchone():
        raise GatewayError(f"claim {from_claim} already {stance} claim {to_claim}")
    with conn:
        cur = conn.execute("INSERT INTO claim_links(from_claim, to_claim, stance, note) VALUES (?,?,?,?)",
                           (from_claim, to_claim, stance, note))
        _audit(conn, actor, "claim.link", "claim_links", cur.lastrowid,
               {"from": from_claim, "to": to_claim, "stance": stance, "note": note})
    return cur.lastrowid


def supersede(conn: sqlite3.Connection, claim_id: int, by: int, reason: str, actor: str | None = None) -> None:
    actor = resolve_actor(actor)
    if not reason or not reason.strip():
        raise GatewayError("a reason is required to supersede a claim")
    if claim_id == by:
        raise GatewayError("a claim cannot supersede itself")
    old = _active_claim(conn, claim_id)
    new = _active_claim(conn, by)
    if old["status"] != "active":
        raise GatewayError(f"claim {claim_id} is already {old['status']}")
    if new["status"] != "active":
        raise GatewayError(f"claim {by} is {new['status']}; the replacement must be active")
    with conn:
        conn.execute("UPDATE claims SET status='superseded', superseded_by=?, status_reason=? WHERE id=?",
                     (by, reason.strip(), claim_id))
        _audit(conn, actor, "claim.supersede", "claims", claim_id, {"by": by, "reason": reason.strip()})


def retract(conn: sqlite3.Connection, claim_id: int, reason: str, actor: str | None = None) -> None:
    actor = resolve_actor(actor)
    if not reason or not reason.strip():
        raise GatewayError("a reason is required to retract a claim")
    old = _active_claim(conn, claim_id)
    if old["status"] != "active":
        raise GatewayError(f"claim {claim_id} is already {old['status']}")
    with conn:
        conn.execute("UPDATE claims SET status='retracted', status_reason=? WHERE id=?",
                     (reason.strip(), claim_id))
        _audit(conn, actor, "claim.retract", "claims", claim_id, {"reason": reason.strip()})


# ------------------------------------------------------------ questions (Phase 2)

def _question(conn, question_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
    if row is None:
        raise GatewayError(f"no question {question_id}")
    return row


def _validate_terms(conn, terms: str | None) -> str | None:
    terms = (terms or "").strip() or None
    if terms:
        try:
            conn.execute("SELECT 1 FROM pages_fts WHERE pages_fts MATCH ? LIMIT 1", (terms,)).fetchall()
        except sqlite3.OperationalError as e:
            raise GatewayError(f"search terms are not a valid full-text query ({e}); "
                               'use plain words, "a phrase", OR, prefix*') from None
    return terms


def add_question(conn: sqlite3.Connection, title: str, *, description: str | None = None,
                 search_terms: str | None = None, aspects: Iterable[str] = (),
                 actor: str | None = None) -> int:
    actor = resolve_actor(actor)
    title = (title or "").strip()
    if not title:
        raise GatewayError("question title is required")
    terms = _validate_terms(conn, search_terms)
    labels = []
    for a in aspects:
        a = (a or "").strip()
        if a and a.casefold() not in {x.casefold() for x in labels}:
            labels.append(a)
    with conn:
        cur = conn.execute("INSERT INTO questions(title, description, search_terms, created_by) VALUES (?,?,?,?)",
                           (title, description, terms, actor))
        qid = cur.lastrowid
        for i, label in enumerate(labels):
            conn.execute("INSERT INTO question_aspects(question_id, label, position) VALUES (?,?,?)",
                         (qid, label, i))
        _audit(conn, actor, "question.add", "questions", qid,
               {"title": title, "description": description, "search_terms": terms, "aspects": labels})
    return qid


def add_aspect(conn: sqlite3.Connection, question_id: int, label: str, *, description: str | None = None,
               actor: str | None = None) -> int:
    actor = resolve_actor(actor)
    _question(conn, question_id)
    label = (label or "").strip()
    if not label:
        raise GatewayError("aspect label is required")
    if conn.execute("SELECT 1 FROM question_aspects WHERE question_id = ? AND label = ? COLLATE NOCASE",
                    (question_id, label)).fetchone():
        raise GatewayError(f"question {question_id} already has an aspect {label!r}")
    pos = conn.execute("SELECT coalesce(max(position) + 1, 0) FROM question_aspects WHERE question_id = ?",
                       (question_id,)).fetchone()[0]
    with conn:
        cur = conn.execute("INSERT INTO question_aspects(question_id, label, description, position) VALUES (?,?,?,?)",
                           (question_id, label, description, pos))
        _audit(conn, actor, "question.aspect", "question_aspects", cur.lastrowid,
               {"question_id": question_id, "label": label, "description": description})
    return cur.lastrowid


def find_aspect(conn: sqlite3.Connection, question_id: int, label: str) -> int:
    row = conn.execute("SELECT id FROM question_aspects WHERE question_id = ? AND label = ? COLLATE NOCASE",
                       (question_id, (label or "").strip())).fetchone()
    if row is None:
        known = [r[0] for r in conn.execute(
            "SELECT label FROM question_aspects WHERE question_id = ? ORDER BY position", (question_id,))]
        raise GatewayError(f"question {question_id} has no aspect {label!r}"
                           + (f" (aspects: {', '.join(known)})" if known else " (it has no aspects yet)"))
    return row[0]


def include_claim(conn: sqlite3.Connection, question_id: int, claim_id: int, *, aspect: str | None = None,
                  note: str | None = None, actor: str | None = None) -> str:
    """Include a claim in a question (or re-include it, or move it to an aspect).
    Returns 'included', 're-included', 'moved' or 'unchanged'."""
    actor = resolve_actor(actor)
    _question(conn, question_id)
    claim = _active_claim(conn, claim_id)
    aspect_id = find_aspect(conn, question_id, aspect) if aspect else None
    existing = conn.execute("SELECT * FROM question_claims WHERE question_id = ? AND claim_id = ?",
                            (question_id, claim_id)).fetchone()
    if claim["status"] != "active" and not (existing and existing["status"] == "included"):
        hint = f"; include claim {claim['superseded_by']} instead" if claim["superseded_by"] else ""
        raise GatewayError(f"claim {claim_id} is {claim['status']}{hint}")
    note = (note or "").strip() or None
    with conn:
        if existing is None:
            conn.execute("INSERT INTO question_claims(question_id, claim_id, aspect_id, note, added_by)"
                         " VALUES (?,?,?,?,?)", (question_id, claim_id, aspect_id, note, actor))
            result = "included"
        else:
            new_aspect = aspect_id if aspect else existing["aspect_id"]
            new_note = note if note is not None else existing["note"]
            if existing["status"] == "excluded":
                result = "re-included"
            elif new_aspect != existing["aspect_id"] or new_note != existing["note"]:
                result = "moved" if new_aspect != existing["aspect_id"] else "noted"
            else:
                return "unchanged"
            conn.execute("UPDATE question_claims SET status = 'included', status_reason = NULL, aspect_id = ?,"
                         " note = ? WHERE question_id = ? AND claim_id = ?",
                         (new_aspect, new_note, question_id, claim_id))
        _audit(conn, actor, f"question.{result.replace('-', '')}", "question_claims", claim_id,
               {"question_id": question_id, "claim_id": claim_id, "aspect": aspect, "note": note})
    return result


def exclude_claim(conn: sqlite3.Connection, question_id: int, claim_id: int, reason: str,
                  actor: str | None = None) -> None:
    actor = resolve_actor(actor)
    if not reason or not reason.strip():
        raise GatewayError("a reason is required to exclude a claim")
    row = conn.execute("SELECT status FROM question_claims WHERE question_id = ? AND claim_id = ?",
                       (question_id, claim_id)).fetchone()
    if row is None:
        raise GatewayError(f"claim {claim_id} is not in question {question_id}")
    if row["status"] == "excluded":
        raise GatewayError(f"claim {claim_id} is already excluded from question {question_id}")
    with conn:
        conn.execute("UPDATE question_claims SET status = 'excluded', status_reason = ?"
                     " WHERE question_id = ? AND claim_id = ?", (reason.strip(), question_id, claim_id))
        _audit(conn, actor, "question.exclude", "question_claims", claim_id,
               {"question_id": question_id, "claim_id": claim_id, "reason": reason.strip()})


# ------------------------------------------------------- document metadata (Phase 3)

META_FIELDS = ("title", "authors", "year", "notes", "doi", "pmid", "url", "container", "publisher",
               "volume", "issue", "page_range", "csl_type", "citekey")
META_SOURCES = ("manual", "crossref", "openalex", "pubmed")
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
CITEKEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_:.\-]*$")


def normalize_doi(doi: str) -> str:
    d = (doi or "").strip()
    d = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", d, flags=re.IGNORECASE)
    if not DOI_RE.match(d):
        raise GatewayError(f"not a DOI: {doi!r} (expected 10.NNNN/…)")
    if re.search(r"[{}\\]", d):
        raise GatewayError(f"DOI {doi!r} contains braces or a backslash; percent-encode them")
    return d.lower()


def _clean_meta(conn, doc_id: int, field: str, value):
    """Validate one metadata value. Empty strings clear a field (None)."""
    if field not in META_FIELDS:
        raise GatewayError(f"unknown metadata field {field!r}; known: {', '.join(META_FIELDS)}")
    if value is None or (isinstance(value, str) and not value.strip()):
        if field == "title":
            raise GatewayError("a document must keep a title")
        return None
    v = value.strip() if isinstance(value, str) else value
    if field == "year":
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise GatewayError(f"year must be a whole number (got {value!r})") from None
        if not -5000 <= v <= 3000:
            raise GatewayError(f"implausible year {v}")
    elif field == "doi":
        v = normalize_doi(v)
    elif field == "pmid":
        if not re.fullmatch(r"\d{1,9}", v):
            raise GatewayError(f"a PMID is digits only (got {value!r})")
    elif field == "url":
        if not re.match(r"^https?://\S+$", v):
            raise GatewayError(f"URL must start with http:// or https:// (got {value!r})")
        if re.search(r"[{}\\]", v):
            raise GatewayError("URL contains braces or a backslash; percent-encode them")
    elif field == "csl_type":
        from .db import CSL_TYPES
        _choice(v, CSL_TYPES, "CSL type")
    elif field == "citekey":
        if not CITEKEY_RE.match(v):
            raise GatewayError(f"citekey {v!r} must start with a letter and use letters, digits, _ : . -")
        other = conn.execute("SELECT id FROM documents WHERE citekey = ? AND id <> ?", (v, doc_id)).fetchone()
        if other:
            raise GatewayError(f"citekey {v!r} is already used by document {other[0]}")
    return v


def set_document_meta(conn: sqlite3.Connection, doc_id: int, fields: dict, *, source: str = "manual",
                      actor: str | None = None) -> dict:
    """Change a document's bibliographic metadata. Returns {field: [old, new]} for changed fields."""
    actor = resolve_actor(actor)
    _choice(source, META_SOURCES, "metadata source")
    row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        raise GatewayError(f"no document {doc_id}")
    changes = {}
    for field, value in fields.items():
        new = _clean_meta(conn, doc_id, field, value)
        old = row[field]
        if new != old:
            changes[field] = [old, new]
    if not changes:
        return {}
    with conn:
        sets = ", ".join(f"{f} = ?" for f in changes)
        conn.execute(f"UPDATE documents SET {sets} WHERE id = ?", [c[1] for c in changes.values()] + [doc_id])
        _audit(conn, actor, "document.meta", "documents", doc_id, {"changes": changes, "source": source})
    return changes
