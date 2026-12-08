"""Phase 2 read-side: questions laid out side by side (grid, matrix, timeline, gaps).

Read-only; shared by the CLI and the dashboard. See BRIEF.md section 11.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field

from . import queries
from .db import STANCES

STRONG_GRADES = ("A", "B", "C")


def questions(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("""
        SELECT q.*,
          (SELECT count(*) FROM question_aspects a WHERE a.question_id = q.id) AS aspect_count,
          (SELECT count(*) FROM question_claims qc WHERE qc.question_id = q.id AND qc.status = 'included')
            AS claim_count,
          (SELECT count(DISTINCT c.document_id) FROM question_claims qc JOIN claims c ON c.id = qc.claim_id
             WHERE qc.question_id = q.id AND qc.status = 'included') AS source_count
        FROM questions q ORDER BY q.id DESC""").fetchall()


def question(conn: sqlite3.Connection, qid: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM questions WHERE id = ?", (qid,)).fetchone()


def aspects(conn: sqlite3.Connection, qid: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM question_aspects WHERE question_id = ? ORDER BY position, id",
                        (qid,)).fetchall()


def members(conn: sqlite3.Connection, qid: int, *, include_excluded: bool = False) -> list[sqlite3.Row]:
    """Claims in the question, with their source and aspect."""
    where = "" if include_excluded else "AND qc.status = 'included'"
    return conn.execute(f"""
        SELECT c.*, qc.aspect_id, qc.note AS inclusion_note, qc.status AS inclusion_status,
               qc.status_reason AS inclusion_reason, qc.added_by, a.label AS aspect,
               d.title AS doc_title, d.year AS doc_year, d.authors AS doc_authors
        FROM question_claims qc
        JOIN claims c ON c.id = qc.claim_id
        JOIN documents d ON d.id = c.document_id
        LEFT JOIN question_aspects a ON a.id = qc.aspect_id
        WHERE qc.question_id = ? {where}
        ORDER BY coalesce(a.position, 1e9), d.year IS NULL, d.year, d.id, c.id""", (qid,)).fetchall()


def sources(rows) -> list[dict]:
    """Distinct source documents among the rows, ordered by year (undated last), then id."""
    seen = {}
    for r in rows:
        seen.setdefault(r["document_id"], {"id": r["document_id"], "title": r["doc_title"],
                                           "year": r["doc_year"], "authors": r["doc_authors"]})
    return sorted(seen.values(), key=lambda s: (s["year"] is None, s["year"] or 0, s["id"]))


def _links_among(conn: sqlite3.Connection, claim_ids: list[int]) -> list[sqlite3.Row]:
    if not claim_ids:
        return []
    marks = ",".join("?" * len(claim_ids))
    return conn.execute(f"""SELECT * FROM claim_links WHERE from_claim IN ({marks}) AND to_claim IN ({marks})""",
                        claim_ids + claim_ids).fetchall()


@dataclass
class Grid:
    aspects: list[dict]                      # [{'id': int|None, 'label': str}], unassigned last if used
    sources: list[dict]
    cells: dict = field(default_factory=dict)  # (aspect_id, document_id) -> [claim rows]
    stances: dict = field(default_factory=dict)  # claim_id -> set of stances it takes part in


def grid(conn: sqlite3.Connection, qid: int) -> Grid:
    rows = members(conn, qid)
    asp = [{"id": a["id"], "label": a["label"], "description": a["description"]} for a in aspects(conn, qid)]
    if any(r["aspect_id"] is None for r in rows):
        asp.append({"id": None, "label": "(unassigned)", "description": None})
    g = Grid(asp, sources(rows))
    for r in rows:
        g.cells.setdefault((r["aspect_id"], r["document_id"]), []).append(r)
    for l in _links_among(conn, [r["id"] for r in rows]):
        g.stances.setdefault(l["from_claim"], set()).add(l["stance"])
        g.stances.setdefault(l["to_claim"], set()).add(l["stance"])
    return g


@dataclass
class Matrix:
    sources: list[dict]
    cells: dict  # (doc_a, doc_b) with doc_a < doc_b -> {stance: count}
    links: list[dict]

    def get(self, a: int, b: int) -> dict:
        return self.cells.get((min(a, b), max(a, b)), {})


def matrix(conn: sqlite3.Connection, qid: int) -> Matrix:
    """Source × source counts of links between the two sources' claims in this question."""
    rows = members(conn, qid)
    doc_of = {r["id"]: r["document_id"] for r in rows}
    cells: dict = defaultdict(lambda: dict.fromkeys(STANCES, 0))
    links = []
    for l in _links_among(conn, list(doc_of)):
        a, b = doc_of[l["from_claim"]], doc_of[l["to_claim"]]
        links.append({"from": l["from_claim"], "to": l["to_claim"], "stance": l["stance"],
                      "from_doc": a, "to_doc": b, "note": l["note"]})
        if a == b:
            continue  # a source arguing with itself is shown in the grid, not here
        cells[(min(a, b), max(a, b))][l["stance"]] += 1
    return Matrix(sources(rows), dict(cells), links)


def timeline(conn: sqlite3.Connection, qid: int) -> list[dict]:
    """[{'year': int|None, 'sources': [{'source': dict, 'claims': [rows]}]}], oldest first, undated last."""
    rows = members(conn, qid)
    by_year: dict = defaultdict(lambda: defaultdict(list))
    src = {s["id"]: s for s in sources(rows)}
    for r in rows:
        by_year[r["doc_year"]][r["document_id"]].append(r)
    out = []
    for year in sorted(by_year, key=lambda y: (y is None, y or 0)):
        out.append({"year": year, "sources": [{"source": src[d], "claims": cl}
                                              for d, cl in sorted(by_year[year].items())]})
    return out


@dataclass
class Gap:
    kind: str
    message: str
    aspect: str | None = None
    refs: dict = field(default_factory=dict)


GAP_KINDS = {
    "empty": "No claims",
    "single_source": "Single source",
    "weak": "Weak evidence only",
    "no_assertion": "No source assertion",
    "uncompared": "Not yet compared",
    "contradiction": "Open contradiction",
    "unassigned": "Unassigned claims",
    "unused_source": "Unused matching source",
}


def gaps(conn: sqlite3.Connection, qid: int, *, unused_limit: int = 20) -> list[Gap]:
    q = question(conn, qid)
    if q is None:
        return []
    rows = members(conn, qid)
    links = _links_among(conn, [r["id"] for r in rows])
    linked_pairs = {(l["from_claim"], l["to_claim"]) for l in links} | {(l["to_claim"], l["from_claim"]) for l in links}
    out: list[Gap] = []
    by_aspect: dict = defaultdict(list)
    for r in rows:
        by_aspect[r["aspect_id"]].append(r)

    for a in aspects(conn, qid):
        cl = by_aspect.get(a["id"], [])
        label = a["label"]
        if not cl:
            out.append(Gap("empty", f"Aspect “{label}” has no claims yet.", label))
            continue
        docs = {r["document_id"] for r in cl}
        if len(docs) == 1:
            r0 = cl[0]
            out.append(Gap("single_source", f"Aspect “{label}” rests on one source: {r0['doc_title']}.",
                           label, {"document_id": r0["document_id"]}))
        if not any(r["grade"] in STRONG_GRADES for r in cl):
            out.append(Gap("weak", f"Aspect “{label}” has no claim graded A–C "
                                   f"(grades: {', '.join(sorted({r['grade'] for r in cl}))}).", label))
        if not any(r["kind"] == "assertion" for r in cl):
            out.append(Gap("no_assertion", f"Aspect “{label}” has only interpretations or hypotheses, "
                                           "no claim a source actually asserts.", label))
        if len(docs) >= 2:
            cross = [(x["id"], y["id"]) for x in cl for y in cl
                     if x["document_id"] < y["document_id"]]
            if cross and not any(p in linked_pairs for p in cross):
                out.append(Gap("uncompared", f"Aspect “{label}” has claims from {len(docs)} sources but none "
                                             "are linked: do they agree, conflict or qualify each other?", label))

    by_id = {r["id"]: r for r in rows}
    for l in links:
        if l["stance"] != "contradicts":
            continue
        a, b = by_id[l["from_claim"]], by_id[l["to_claim"]]
        if a["status"] == "active" and b["status"] == "active":
            out.append(Gap("contradiction", f"Claim #{a['id']} ({a['doc_title']}) contradicts claim #{b['id']} "
                                            f"({b['doc_title']}). Recorded, not resolved: more sources may help.",
                           a["aspect"], {"claims": [a["id"], b["id"]]}))

    unassigned = [r["id"] for r in rows if r["aspect_id"] is None]
    if unassigned and aspects(conn, qid):
        out.append(Gap("unassigned", f"{len(unassigned)} included claim(s) have no aspect: "
                                     + ", ".join(f"#{i}" for i in unassigned) + ".", None, {"claims": unassigned}))

    if q["search_terms"]:
        used = {r["document_id"] for r in rows}
        hits: dict = {}
        for h in queries.search(conn, q["search_terms"], limit=500):
            if h["document_id"] in used:
                continue
            hits.setdefault(h["document_id"], {"title": h["title"], "pages": []})["pages"].append(h["page_no"])
        for doc_id, info in list(hits.items())[:unused_limit]:
            pages = sorted(info["pages"])
            out.append(Gap("unused_source", f"{info['title']} matches the search terms (p. "
                                            + ", ".join(map(str, pages[:8])) + ("…" if len(pages) > 8 else "")
                                            + ") but contributes no claims.", None,
                           {"document_id": doc_id, "pages": pages}))
    return out


def candidates(conn: sqlite3.Connection, qid: int, limit: int = 40) -> list[sqlite3.Row]:
    """Active claims not yet in the question that are probably relevant: they share an entity with an
    included claim, or sit on a page matching the search terms. With neither signal, recent claims."""
    q = question(conn, qid)
    if q is None:
        return []
    in_q = {r[0] for r in conn.execute("SELECT claim_id FROM question_claims WHERE question_id = ?", (qid,))}
    reasons: dict[int, set] = defaultdict(set)
    for r in conn.execute("""
            SELECT DISTINCT ce2.claim_id FROM question_claims qc
            JOIN claim_entities ce1 ON ce1.claim_id = qc.claim_id
            JOIN claim_entities ce2 ON ce2.entity_id = ce1.entity_id
            WHERE qc.question_id = ? AND qc.status = 'included'""", (qid,)):
        reasons[r[0]].add("shares an entity")
    if q["search_terms"]:
        pages = {(h["document_id"], h["page_no"]) for h in queries.search(conn, q["search_terms"], limit=500)}
        for r in conn.execute("SELECT id, document_id, page_no FROM claims WHERE status = 'active'"):
            if (r["document_id"], r["page_no"]) in pages:
                reasons[r["id"]].add("page matches search terms")
    ids = [i for i in reasons if i not in in_q]
    if not ids and not in_q and not q["search_terms"]:
        ids = [r[0] for r in conn.execute("SELECT id FROM claims WHERE status = 'active' ORDER BY id DESC LIMIT ?",
                                          (limit,))]
        reasons = defaultdict(set, {i: {"recent"} for i in ids})
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = conn.execute(f"""SELECT c.*, d.title AS doc_title FROM claims c JOIN documents d ON d.id = c.document_id
                            WHERE c.id IN ({marks}) AND c.status = 'active' ORDER BY c.id DESC LIMIT ?""",
                        ids + [limit]).fetchall()
    return [dict(r, why=", ".join(sorted(reasons[r["id"]]))) for r in rows]
