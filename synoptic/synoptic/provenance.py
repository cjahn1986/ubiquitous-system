"""Provenance report ("nutrition label") for a question — BRIEF.md section 12. Read-only.

It puts ground rule 8 ("say what you used") into practice: every claim with its anchor and
author, the evidence profile, the open gaps, the sources used and the library documents not used.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone

from . import __version__, cite, extraction, queries, synopsis
from .db import CLAIM_KINDS, GRADES, STANCES

PASSIVE = {"supports": "supported by", "contradicts": "contradicted by",
           "qualifies": "qualified by", "duplicates": "duplicated by"}


def build(conn: sqlite3.Connection, qid: int) -> dict | None:
    q = synopsis.question(conn, qid)
    if q is None:
        return None
    keys = cite.citekeys(conn)
    members = synopsis.members(conn, qid)
    ids = [m["id"] for m in members]
    profile = {k: dict.fromkeys(GRADES, 0) for k in CLAIM_KINDS}
    for m in members:
        profile[m["kind"]][m["grade"]] += 1
    links = synopsis.matrix(conn, qid).links
    stance_counts = Counter(l["stance"] for l in links)

    claims, origins = [], {}
    for m in members:
        origin = extraction.claim_origin(conn, m["id"])
        if origin:
            origins[m["id"]] = origin
        rel = [{"stance": l["stance"] if l["direction"] == "out" else PASSIVE[l["stance"]], "claim": l["other"]}
               for l in queries.claim_links(conn, m["id"]) if l["other"] in ids]
        claims.append({
            "id": m["id"], "aspect": m["aspect"], "statement": m["statement"], "kind": m["kind"], "grade": m["grade"],
            "quote": " ".join(m["quote"].split()), "document_id": m["document_id"], "page": m["page_no"],
            "locator": queries.page_ref(conn, m["document_id"], m["page_no"]),
            "citekey": keys[m["document_id"]], "created_by": m["created_by"], "created_at": m["created_at"],
            "included_by": m["added_by"], "inclusion_note": m["inclusion_note"],
            "entities": [e["name"] for e in queries.claim_entities(conn, m["id"])], "links": rel,
            "origin": None if origin is None else {k: origin[k] for k in (
                "proposal_id", "proposed_by", "batch", "accepted_by", "edited")}})

    used_ids = sorted({m["document_id"] for m in members})
    used = [conn.execute("SELECT * FROM documents WHERE id = ?", (d,)).fetchone() for d in used_ids]
    not_in = f"WHERE d.id NOT IN ({','.join('?' * len(used_ids))})" if used_ids else ""
    unused = conn.execute(f"""SELECT d.*, (SELECT count(*) FROM claims c WHERE c.document_id = d.id
                                            AND c.status = 'active') AS claim_count
                              FROM documents d {not_in} ORDER BY d.id""", used_ids).fetchall()
    gap_list = synopsis.gaps(conn, qid)
    matching = {g.refs["document_id"] for g in gap_list if g.kind == "unused_source"}

    trail = conn.execute(f"""
        SELECT ts, actor, action, target_table, target_id FROM audit_log
        WHERE (target_table = 'claims' AND target_id IN ({','.join('?' * len(ids)) or 'NULL'}))
           OR (target_table = 'questions' AND target_id = ?)
           OR (target_table = 'question_claims' AND json_extract(payload, '$.question_id') = ?)
           OR (target_table = 'question_aspects' AND json_extract(payload, '$.question_id') = ?)
           OR (target_table = 'proposals' AND target_id IN ({','.join('?' * len(origins)) or 'NULL'}))
        ORDER BY id""", ids + [qid, qid, qid] + [o["proposal_id"] for o in origins.values()]).fetchall()

    return {
        "question": {"id": q["id"], "title": q["title"], "description": q["description"],
                     "search_terms": q["search_terms"], "created_by": q["created_by"], "created_at": q["created_at"]},
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator": f"Synoptic {__version__}",
        "profile": profile, "links": {s: stance_counts.get(s, 0) for s in STANCES},
        "assisted": {"claims": len(origins), "of": len(members),
                     "proposers": sorted({o["proposed_by"] for o in origins.values()}),
                     "edited": sum(1 for o in origins.values() if o["edited"])},
        "aspects": [a["label"] for a in synopsis.aspects(conn, qid)],
        "claims": claims,
        "gaps": [{"kind": g.kind, "label": synopsis.GAP_KINDS[g.kind], "message": g.message, "aspect": g.aspect}
                 for g in gap_list],
        "sources_used": [{"document_id": d["id"], "citekey": keys[d["id"]], "reference": cite.reference(d),
                          "kind": d["kind"], "claims": sum(1 for c in claims if c["document_id"] == d["id"])}
                         for d in used],
        "not_used": [{"document_id": d["id"], "citekey": keys[d["id"]], "reference": cite.reference(d),
                      "kind": d["kind"], "active_claims": d["claim_count"],
                      "matches_search_terms": d["id"] in matching} for d in unused],
        "audit_trail": [dict(r) for r in trail],
    }


def _md_escape(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def markdown(report: dict) -> str:
    q = report["question"]
    L = [f"# Provenance: {q['title']}", ""]
    if q["description"]:
        L += [q["description"], ""]
    L += [f"*Generated {report['generated_at']} by {report['generator']}. Question opened by "
          f"{q['created_by']} on {q['created_at'][:10]}"
          + (f"; search terms `{q['search_terms']}`" if q["search_terms"] else "") + ".*", ""]

    claims = report["claims"]
    L += ["## Evidence profile", "",
          f"{len(claims)} claim(s) from {len(report['sources_used'])} source(s). Links among them: "
          + ", ".join(f"{v} {k}" for k, v in report["links"].items()) + ".", "",
          "| Kind | " + " | ".join(GRADES) + " | Total |", "|---|" + "---|" * (len(GRADES) + 1)]
    for kind, row in report["profile"].items():
        L.append(f"| {kind} | " + " | ".join(str(row[g]) for g in GRADES) + f" | {sum(row.values())} |")
    a = report.get("assisted") or {}
    if a.get("claims"):
        L += ["", f"{a['claims']} of {a['of']} claims came from assisted extraction (proposed by "
              f"{', '.join(a['proposers'])}, accepted by a reviewer; {a['edited']} edited on acceptance)."]
    L += ["", "Grades: A direct/replicated · B single direct study or primary document · C secondary or expert · "
          "D anecdote/tradition · E speculative or unknown reliability.", ""]

    L += ["## Claims", ""]
    order = report["aspects"] + [None]
    for aspect in order:
        group = [c for c in claims if c["aspect"] == aspect]
        if not group and aspect is not None:
            L += [f"### {aspect}", "", "*No claims.*", ""]
            continue
        if not group:
            continue
        L += [f"### {aspect if aspect is not None else '(no aspect)'}", ""]
        for c in group:
            L.append(f"- **#{c['id']}** ({c['kind']}, grade {c['grade']}) {c['statement']} "
                     f"[@{c['citekey']}, {c['locator']}]")
            L.append(f"  > “{c['quote']}”")
            meta = f"  Added by {c['created_by']} on {c['created_at'][:10]}"
            if c["included_by"] != c["created_by"]:
                meta += f"; included by {c['included_by']}"
            if c["entities"]:
                meta += "; entities: " + ", ".join(c["entities"])
            o = c.get("origin")
            if o:
                meta += (f"; proposed by {o['proposed_by']}" + (f" (batch {o['batch']})" if o["batch"] else "")
                         + f" as proposal #{o['proposal_id']}, accepted by {o['accepted_by']}"
                         + (f", edited: {', '.join(o['edited'])}" if o["edited"] else ", unchanged"))
            L.append(meta + ".")
            if c["links"]:
                L.append("  " + "; ".join(f"{l['stance']} #{l['claim']}" for l in c["links"]) + ".")
            if c["inclusion_note"]:
                L.append(f"  Note: {c['inclusion_note']}")
        L.append("")

    L += ["## Open gaps", ""]
    L += [f"- **{g['label']}** — {g['message']}" for g in report["gaps"]] or ["*None found.*"]
    L += ["", "## Sources used", ""]
    L += [f"- [@{s['citekey']}] {s['reference']} ({s['claims']} claim(s))" for s in report["sources_used"]] \
        or ["*None.*"]
    L += ["", "## Library documents not used", ""]
    if report["not_used"]:
        for d in report["not_used"]:
            flags = []
            if d["matches_search_terms"]:
                flags.append("**matches the search terms**")
            if d["active_claims"]:
                flags.append(f"{d['active_claims']} claim(s) elsewhere")
            L.append(f"- [@{d['citekey']}] {d['reference']}" + (f" — {', '.join(flags)}" if flags else ""))
    else:
        L.append("*Every library document contributes to this question.*")
    L += ["", "## Audit trail", "", "| When (UTC) | Who | Action | Target |", "|---|---|---|---|"]
    L += [f"| {r['ts'][:19].replace('T', ' ')} | {_md_escape(r['actor'])} | {r['action']} | "
          f"{r['target_table']} #{r['target_id']} |" for r in report["audit_trail"]]
    L += ["", "*Citation keys match `syn cite --question " + str(q["id"]) + "` (BibTeX or CSL-JSON), so this file "
          "renders with Pandoc: `pandoc report.md --citeproc --bibliography refs.bib`.*", ""]
    return "\n".join(L)


def as_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n"
