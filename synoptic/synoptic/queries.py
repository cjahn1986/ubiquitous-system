"""Read-only queries shared by the CLI and the dashboard."""
from __future__ import annotations

import re
import sqlite3


def documents(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("""
        SELECT d.*,
               (SELECT count(*) FROM pages p WHERE p.document_id = d.id AND p.method = 'ocr') AS ocr_pages,
               (SELECT count(*) FROM pages p WHERE p.document_id = d.id AND p.method = 'none') AS empty_pages,
               (SELECT count(*) FROM claims c WHERE c.document_id = d.id AND c.status = 'active') AS claim_count
        FROM documents d ORDER BY d.id DESC""").fetchall()


def document(conn: sqlite3.Connection, doc_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()


def pages(conn: sqlite3.Connection, doc_id: int) -> list[sqlite3.Row]:
    return conn.execute("""
        SELECT p.*, (SELECT count(*) FROM claims c WHERE c.document_id = p.document_id
                     AND c.page_no = p.page_no) AS claim_count
        FROM pages p WHERE p.document_id = ? ORDER BY p.page_no""", (doc_id,)).fetchall()


def page(conn: sqlite3.Connection, doc_id: int, page_no: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM pages WHERE document_id = ? AND page_no = ?",
                        (doc_id, page_no)).fetchone()


def page_ref(conn: sqlite3.Connection, doc_id: int, page_no: int, prefix: str = "p. ") -> str:
    """How to cite a page: its citation label if it has one (B31, 424a24, 1.14), else "p. N"."""
    r = conn.execute("SELECT label FROM pages WHERE document_id = ? AND page_no = ?", (doc_id, page_no)).fetchone()
    return r["label"] if r is not None and r["label"] else f"{prefix}{page_no}"


def _fts_query(q: str) -> str:
    """Turn free text into a safe FTS5 query: each word becomes a quoted prefix-free term."""
    words = re.findall(r"\w+", q, flags=re.UNICODE)
    return " ".join(f'"{w}"' for w in words)


def search(conn: sqlite3.Connection, q: str, limit: int = 50) -> list[sqlite3.Row]:
    """Full-text search. Plain words are ANDed; FTS5 syntax ("phrase", OR, NEAR, prefix*) is honoured."""
    if not q.strip():
        return []
    sql = """
        SELECT p.document_id, p.page_no, d.title, p.method,
               snippet(pages_fts, 0, '[[', ']]', ' … ', 16) AS snippet
        FROM pages_fts JOIN pages p ON p.rowid = pages_fts.rowid
        JOIN documents d ON d.id = p.document_id
        WHERE pages_fts MATCH ? ORDER BY bm25(pages_fts) LIMIT ?"""
    try:
        return conn.execute(sql, (q, limit)).fetchall()
    except sqlite3.OperationalError:
        safe = _fts_query(q)
        return conn.execute(sql, (safe, limit)).fetchall() if safe else []


def claims(conn: sqlite3.Connection, *, doc: int | None = None, entity: int | None = None,
           kind: str | None = None, grade: str | None = None, status: str | None = None,
           text: str | None = None) -> list[sqlite3.Row]:
    where, args = [], []
    if doc is not None:
        where.append("c.document_id = ?"); args.append(doc)
    if entity is not None:
        where.append("c.id IN (SELECT claim_id FROM claim_entities WHERE entity_id = ?)"); args.append(entity)
    if kind:
        where.append("c.kind = ?"); args.append(kind)
    if grade:
        where.append("c.grade = ?"); args.append(grade.upper())
    if status:
        where.append("c.status = ?"); args.append(status)
    if text:
        where.append("(c.statement LIKE ? OR c.quote LIKE ?)"); args += [f"%{text}%"] * 2
    sql = f"""
        SELECT c.*, d.title AS doc_title,
          (SELECT count(*) FROM claim_links l WHERE l.stance = 'contradicts'
             AND (l.from_claim = c.id OR l.to_claim = c.id)) AS contradictions
        FROM claims c JOIN documents d ON d.id = c.document_id
        {'WHERE ' + ' AND '.join(where) if where else ''}
        ORDER BY c.id DESC"""
    return conn.execute(sql, args).fetchall()


def claim(conn: sqlite3.Connection, claim_id: int) -> sqlite3.Row | None:
    return conn.execute("""SELECT c.*, d.title AS doc_title FROM claims c
                           JOIN documents d ON d.id = c.document_id WHERE c.id = ?""", (claim_id,)).fetchone()


def claim_entities(conn: sqlite3.Connection, claim_id: int) -> list[sqlite3.Row]:
    return conn.execute("""SELECT e.id, e.name, e.type, ce.role FROM claim_entities ce
                           JOIN entities e ON e.id = ce.entity_id WHERE ce.claim_id = ?
                           ORDER BY ce.role, e.name""", (claim_id,)).fetchall()


def claim_links(conn: sqlite3.Connection, claim_id: int) -> list[dict]:
    """Links in both directions, phrased from this claim's point of view."""
    out = []
    for r in conn.execute("""SELECT l.*, c.statement AS other_statement, c.status AS other_status
                             FROM claim_links l JOIN claims c ON c.id = l.to_claim
                             WHERE l.from_claim = ?""", (claim_id,)):
        out.append({"direction": "out", "other": r["to_claim"], "stance": r["stance"], "note": r["note"],
                    "other_statement": r["other_statement"], "other_status": r["other_status"]})
    for r in conn.execute("""SELECT l.*, c.statement AS other_statement, c.status AS other_status
                             FROM claim_links l JOIN claims c ON c.id = l.from_claim
                             WHERE l.to_claim = ?""", (claim_id,)):
        out.append({"direction": "in", "other": r["from_claim"], "stance": r["stance"], "note": r["note"],
                    "other_statement": r["other_statement"], "other_status": r["other_status"]})
    return out


def entities(conn: sqlite3.Connection, type_: str | None = None) -> list[sqlite3.Row]:
    where = "WHERE e.type = ?" if type_ else ""
    return conn.execute(f"""
        SELECT e.*,
          (SELECT count(DISTINCT ce.claim_id) FROM claim_entities ce JOIN claims c ON c.id = ce.claim_id
             WHERE ce.entity_id = e.id AND c.status = 'active') AS claim_count,
          (SELECT group_concat(alias, ', ') FROM entity_aliases a WHERE a.entity_id = e.id) AS aliases
        FROM entities e {where} ORDER BY claim_count DESC, e.name COLLATE NOCASE""",
        (type_,) if type_ else ()).fetchall()


def entity(conn: sqlite3.Connection, entity_id: int) -> sqlite3.Row | None:
    return conn.execute("""SELECT e.*, (SELECT group_concat(alias, ', ') FROM entity_aliases a
                           WHERE a.entity_id = e.id) AS aliases FROM entities e WHERE e.id = ?""",
                        (entity_id,)).fetchone()


def co_entities(conn: sqlite3.Connection, entity_id: int) -> list[sqlite3.Row]:
    """Entities that appear in the same claims as this one, with the number of shared claims."""
    return conn.execute("""
        SELECT e.id, e.name, e.type, count(DISTINCT a.claim_id) AS shared
        FROM claim_entities a JOIN claim_entities b ON a.claim_id = b.claim_id
        JOIN entities e ON e.id = b.entity_id
        WHERE a.entity_id = ? AND b.entity_id <> ?
        GROUP BY e.id ORDER BY shared DESC, e.name""", (entity_id, entity_id)).fetchall()


def audit(conn: sqlite3.Connection, limit: int = 50) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def stats(conn: sqlite3.Connection) -> dict:
    q = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "documents": q("SELECT count(*) FROM documents"),
        "pages": q("SELECT count(*) FROM pages"),
        "ocr_pages": q("SELECT count(*) FROM pages WHERE method = 'ocr'"),
        "claims": q("SELECT count(*) FROM claims WHERE status = 'active'"),
        "entities": q("SELECT count(*) FROM entities"),
        "contradictions": q("SELECT count(*) FROM claim_links WHERE stance = 'contradicts'"),
    }
