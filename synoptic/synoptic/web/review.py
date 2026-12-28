"""Review screen (Phase 4): pending proposals grouped by document and page, with Accept (editable)
and Reject forms, bulk decisions, decided proposals by status, and how each extractor is doing."""
from __future__ import annotations

from urllib.parse import urlencode

from .. import extraction, gateway, queries
from ..db import CLAIM_KINDS, GRADES, PROPOSAL_STATUSES
from .render import Ctx, form, grade_badge, h, kind_badge, options, page_html, select


def _pct(x) -> str:
    return "—" if x is None else f"{round(100 * x)}%"


def _context_html(p: dict) -> str:
    c = p.get("context")
    if not c:
        return f"<blockquote>“{h(' '.join(p['quote'].split()))}”</blockquote>"
    return f"<div class=ctx>{h(c['before'])}<mark>{h(c['match'])}</mark>{h(c['after'])}</div>"


def _flags_html(p: dict) -> str:
    out = []
    for key, ids in sorted(p["flags"].items()):
        if key == "overlaps_claim":
            links = ", ".join(f"<a href='/claims?id={i}'>#{i}</a>" for i in ids)
            out.append(f"<span class=flag>overlaps claim {links}</span>")
        elif key == "previously_rejected":
            links = ", ".join(f"<a href='/review?status=rejected#p{i}'>#{i}</a>" for i in ids)
            out.append(f"<span class=flag>same quote rejected before ({links})</span>")
    return "".join(out)


def _accept_form(conn, ctx: Ctx, p: dict, questions: list, back: str) -> str:
    aspects = []
    if p["question_id"]:
        aspects = [r[0] for r in conn.execute(
            "SELECT label FROM question_aspects WHERE question_id = ? ORDER BY position", (p["question_id"],))]
    inner = (
        f"<label>Statement<textarea name=statement>{h(p['statement'])}</textarea></label>"
        f"<div class=row>{select('kind', CLAIM_KINDS, p['kind'], 'Kind', None)}"
        f"{select('grade', GRADES, p['grade'], 'Grade', None)}</div>"
        f"<label>Entities (one NAME:TYPE:ROLE per line)<textarea name=entities>"
        f"{h(chr(10).join(p['entity_specs']))}</textarea></label>"
        f"<div class=row>{select('question', [(q['id'], f'#{q[0]} {q[1][:40]}') for q in questions], p['question_id'], 'Question', 'none')}"
        f"{select('aspect', aspects, p['aspect'], 'Aspect', 'none')}</div>"
        "<label>Note (optional)<input name=note></label>")
    return form(ctx, f"/proposals/{p['id']}/accept", inner, button="Accept as claim", back=back)


def _reject_form(ctx: Ctx, p: dict, back: str) -> str:
    inner = "<label>Reason (required)<input name=reason required></label>"
    return form(ctx, f"/proposals/{p['id']}/reject", inner, button="Reject", back=back)


def _card(conn, ctx: Ctx, p: dict, questions: list, back: str) -> str:
    target = ""
    if p["question_id"]:
        target = (f" · for <a href='/question/{p['question_id']}'>question #{p['question_id']}</a>"
                  + (f" / {h(p['aspect'])}" if p["aspect"] else ""))
    check = (f"<input type=checkbox name=ids value={p['id']} form=bulk aria-label='select proposal {p['id']}'>"
             if ctx.writable else "")
    ents = "".join(f"<span class=chip>{h(s)}</span>" for s in p["entity_specs"])
    rationale = f"<div class=small><span class=muted>Rationale:</span> {h(p['rationale'])}</div>" if p["rationale"] else ""
    actions = ""
    if ctx.writable:
        actions = (f"<div class=actions><div>{_accept_form(conn, ctx, p, questions, back)}</div>"
                   f"<div>{_reject_form(ctx, p, back)}</div></div>")
    return (f"<div class=proposal id=p{p['id']}><div class=head>{check}<b>#{p['id']}</b> {kind_badge(p['kind'])} "
            f"{grade_badge(p['grade'])} <span>{h(p['statement'])}</span></div>"
            f"<div class='small muted'>proposed by {h(p['proposed_by'])}"
            + (f" · batch <a href='/review?{urlencode({'batch': p['batch']})}'>{h(p['batch'])}</a>" if p["batch"] else "")
            + f" · {h(p['proposed_at'])}{target}</div>"
            f"{_flags_html(p)}{_context_html(p)}{rationale}{ents}{actions}</div>")


def _stats_table(conn) -> str:
    rows = extraction.stats(conn)
    if not rows:
        return ""
    out = ["<h2>How the extractors are doing</h2><table><tr><th>Proposer / batch</th><th class=n>Submitted</th>"
           "<th class=n>Refused</th><th class=n>Dup.</th><th class=n>Pending</th><th class=n>Accepted</th>"
           "<th class=n>…edited</th><th class=n>Rejected</th><th class=n>Withdrawn</th><th class=n>Acceptance</th>"
           "<th class=n>Edit rate</th><th>Fields edited</th></tr>"]
    for r in rows:
        label = (f"<b>{h(r['proposed_by'])}</b> (all)" if r["batch"] is None else
                 f"{h(r['proposed_by'])} / <a href='/review?{urlencode({'batch': r['batch'], 'status': 'all'})}'>"
                 f"{h(r['batch'])}</a>")
        out.append(f"<tr><td>{label}</td><td class=n>{r['submitted']}</td><td class=n>{r['refused']}</td>"
                   f"<td class=n>{r['duplicates']}</td><td class=n>{r['pending']}</td><td class=n>{r['accepted']}</td>"
                   f"<td class=n>{r['accepted_edited']}</td><td class=n>{r['rejected']}</td>"
                   f"<td class=n>{r['withdrawn']}</td><td class=n>{_pct(r['acceptance_rate'])}</td>"
                   f"<td class=n>{_pct(r['edit_rate'])}</td>"
                   f"<td class=small>{h(', '.join(f'{k} {v}' for k, v in r['edited_fields'].items()))}</td></tr>")
    out.append("</table><p class='small muted'>Refused = rejected by the quote check on entry (not stored). "
               "Acceptance = accepted ÷ (accepted + rejected). Edit rate = accepted with edits ÷ accepted.</p>")
    return "".join(out)


def _decided_table(conn, rows: list) -> str:
    if not rows:
        return "<p class=empty>No proposals match.</p>"
    out = ["<table><tr><th class=n>#</th><th>Proposal</th><th>Source</th><th>Decision</th></tr>"]
    for p in rows:
        result = ""
        if p["claim_id"]:
            result = f" → <a href='/claims?id={p['claim_id']}'>claim #{p['claim_id']}</a>"
        decision = (f"<span class=badge>{h(p['status'])}</span>{result}" +
                    (f"<div class=small>{h(p['decided_by'])}, {h((p['decided_at'] or '')[:16])}</div>" if p["decided_by"] else "")
                    + (f"<div class=small>{h(p['decision_note'])}</div>" if p["decision_note"] else ""))
        out.append(f"<tr id=p{p['id']}><td class=n>{p['id']}</td><td>{kind_badge(p['kind'])} {grade_badge(p['grade'])} "
                   f"{h(p['statement'])}<blockquote>“{h(' '.join(p['quote'].split()))}”</blockquote>"
                   f"<div class='small muted'>by {h(p['proposed_by'])}"
                   + (f" · batch {h(p['batch'])}" if p["batch"] else "") + "</div></td>"
                   f"<td class=small><a href='/doc/{p['document_id']}?page={p['page_no']}'>{h(p['document_title'])}</a>"
                   f"<br>{h(queries.page_ref(conn, p['document_id'], p['page_no']))}</td><td>{decision}</td></tr>")
    out.append("</table>")
    return "".join(out)


def review(conn, ctx: Ctx) -> str:
    status = ctx.qs.get("status") or "pending"
    if status not in PROPOSAL_STATUSES + ("all",):
        status = "pending"
    doc = ctx.qs.get("doc")
    doc = int(doc) if doc and doc.isdigit() else None
    batch = ctx.qs.get("batch") or None
    rows = extraction.proposals(conn, status=status, document_id=doc, batch=batch,
                                with_context=(status == "pending"))
    batches = [r[0] for r in conn.execute("SELECT DISTINCT batch FROM proposals WHERE batch IS NOT NULL ORDER BY batch")]
    docs = [(r[0], f"#{r[0]} {r[1][:40]}") for r in conn.execute(
        "SELECT DISTINCT d.id, d.title FROM proposals p JOIN documents d ON d.id = p.document_id ORDER BY d.id")]
    filters = (f"<form class=filters method=get action=/review>"
               f"{select('status', PROPOSAL_STATUSES + ('all',), status, 'Status', None)}"
               f"{select('doc', docs, doc, 'Document')}{select('batch', batches, batch, 'Batch')}"
               "<button>Show</button></form>")
    counts = dict(conn.execute("SELECT status, count(*) FROM proposals GROUP BY status").fetchall())
    stats = "".join(f"<span><b>{counts.get(s, 0)}</b>{s}</span>" for s in PROPOSAL_STATUSES)
    back = ctx.path
    if status == "pending":
        if rows:
            questions = conn.execute("SELECT id, title FROM questions ORDER BY id").fetchall()
            groups, body_parts, last = {}, [], None
            for p in rows:
                groups.setdefault((p["document_id"], p["document_title"], p["page_no"]), []).append(p)
            for (doc_id, title, page_no), items in groups.items():
                if doc_id != last:
                    body_parts.append(f"<h2><a href='/doc/{doc_id}'>{h(title)}</a></h2>")
                    last = doc_id
                body_parts.append(f"<h3><a href='/doc/{doc_id}?page={page_no}'>Page {page_no}</a> · "
                                  f"{len(items)} proposal(s)</h3>")
                body_parts += [_card(conn, ctx, p, questions, back) for p in items]
            bulk = ""
            if ctx.writable:
                bulk = ("<div class=bulk>" + form(
                    ctx, "/proposals/bulk",
                    f"<div class=row>{select('action', [('accept', 'Accept as proposed'), ('reject', 'Reject')], 'accept', 'Selected proposals', None)}"
                    "<label>Reason (needed to reject)<input name=reason></label></div>",
                    cls="inline", button="Apply to selected", back=back).replace(
                    '<form method="post"', '<form id="bulk" method="post"', 1) + "</div>")
            listing = bulk + "".join(body_parts)
        else:
            listing = ("<p class=empty>No proposals are waiting for review. Make some with "
                       "<code>syn extract DOC</code> and <code>syn propose import FILE --actor claude</code>.</p>")
    else:
        listing = _decided_table(conn, rows)
    intro = ("<p class='small muted'>Proposed claims are checked against their page on entry, but they are not "
             "claims until you accept them. Accepting re-checks the quote and records any change you make as "
             "[proposed, accepted]. A proposal cannot be accepted by whoever proposed it. Decisions are final.</p>")
    body = (f"<h1>Review</h1>{intro}<div class=stats>{stats}</div>{filters}{listing}{_stats_table(conn)}")
    return page_html("Review", "review", body, ctx)


# ------------------------------------------------------------------ write actions

def _entities(text) -> list[str]:
    return [line.strip() for line in str(text or "").replace("\r", "").split("\n") if line.strip()]


def act_accept(conn, f, actor, m):
    pid = int(m.group(1))
    edits = {"statement": str(f.get("statement", "")).replace("\r\n", "\n") if "statement" in f else None,
             "kind": f.get("kind") or None, "grade": f.get("grade") or None,
             "entities": _entities(f.get("entities")) if "entities" in f else None,
             "question_id": f.get("question", "") if "question" in f else None,
             "aspect": f.get("aspect", "") if "aspect" in f else None}
    cid = gateway.accept_proposal(conn, pid, edits=edits, note=f.get("note") or None, actor=actor)
    edited = extraction.claim_origin(conn, cid)["edited"]
    return (f"Proposal #{pid} accepted as claim #{cid}" + (f" (edited: {', '.join(edited)})." if edited else "."),
            f.get("back") or "/review")


def act_reject(conn, f, actor, m):
    pid = int(m.group(1))
    gateway.reject_proposal(conn, pid, f.get("reason", ""), actor=actor)
    return f"Proposal #{pid} rejected (kept on record with the reason)."


def act_bulk(conn, f, actor, _m):
    raw = f.get("ids") or []
    ids = [int(x) for x in (raw if isinstance(raw, list) else [raw]) if str(x).isdigit()]
    if not ids:
        raise gateway.GatewayError("select at least one proposal")
    action = f.get("action")
    if action not in ("accept", "reject"):
        raise gateway.GatewayError("choose accept or reject")
    if action == "reject" and not str(f.get("reason", "")).strip():
        raise gateway.GatewayError("a reason is required to reject proposals")
    done, failed = [], []
    for pid in ids:
        try:
            if action == "accept":
                done.append(f"#{pid} → claim #{gateway.accept_proposal(conn, pid, actor=actor)}")
            else:
                gateway.reject_proposal(conn, pid, f["reason"], actor=actor)
                done.append(f"#{pid}")
        except gateway.GatewayError as e:
            failed.append(f"#{pid}: {e}")
    verb = "Accepted" if action == "accept" else "Rejected"
    msg = (f"{verb} {len(done)}: {', '.join(done)}." if done else f"{verb} none.")
    if failed:
        msg += f" Not done ({len(failed)}): " + "; ".join(failed)
    return msg
