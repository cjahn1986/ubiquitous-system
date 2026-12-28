"""Questions list and the Question (synopsis) screen: grid, matrix, timeline, gaps, forms."""
from __future__ import annotations

from .. import queries, synopsis
from . import exports
from .render import STANCE_MARK, Ctx, form, grade_badge, h, kind_badge, options, page_html, select, stance_marks


def questions(conn, ctx: Ctx) -> str:
    rows = synopsis.questions(conn)
    add = form(ctx, "/questions/new", (
        "<label>Question<input name=title required size=60 placeholder='What do the sources say about…?'></label>"
        "<label>Description<textarea name=description rows=2></textarea></label>"
        "<div class=row><label>Aspects, one per line<textarea name=aspects rows=3 "
        "placeholder='Effect&#10;Dose&#10;Who reported it'></textarea></label>"
        "<label>Search terms (to find unused sources)<input name=terms placeholder='mandrake OR mandragora'></label></div>"),
        button="Open question")
    add = f"<details{' open' if not rows else ''}><summary>Open a new question</summary>{add}</details>" if add else ""
    if not rows:
        body = f"<h1>Questions</h1>{add}<div class=empty>No questions yet. A question gathers claims from many " \
               "sources side by side.</div>"
        return page_html("Questions", "questions", body, ctx)
    tr = "".join(f"<tr><td><a href='/question/{q['id']}'>{h(q['title'])}</a>"
                 f"<div class='small muted'>{h((q['description'] or '')[:140])}</div></td>"
                 f"<td class=n>{q['aspect_count']}</td><td class=n>{q['claim_count']}</td>"
                 f"<td class=n>{q['source_count']}</td><td class='small muted'>{h(q['created_by'])}, "
                 f"{h(q['created_at'][:10])}</td></tr>" for q in rows)
    body = (f"<h1>Questions</h1>{add}<table><tr><th>Question</th><th class=n>Aspects</th><th class=n>Claims</th>"
            f"<th class=n>Sources</th><th>Opened</th></tr>{tr}</table>")
    return page_html("Questions", "questions", body, ctx)


def _src_head(s: dict) -> str:
    year = f" <span class=muted>({h(s['year'])})</span>" if s["year"] else " <span class=muted>(undated)</span>"
    return f"<a href='/doc/{s['id']}'>{h(s['title'])}</a>{year}"


def _claim_line(r, stances=None, note=True) -> str:
    inactive = r["status"] != "active"
    return (f"<div class='cell-claim{' inactive' if inactive else ''}'><a href='/claims?id={r['id']}'>#{r['id']}</a> "
            f"{kind_badge(r['kind'])} {grade_badge(r['grade'])}{stance_marks(stances)} "
            f"<span class=statement>{h(r['statement'])}</span>"
            + (f" <span class=badge>{h(r['status'])}</span>" if inactive else "")
            + (f"<div class='small muted'>note: {h(r['inclusion_note'])}</div>" if note and r["inclusion_note"] else "")
            + "</div>")


def grid_html(g: synopsis.Grid) -> str:
    if not g.sources:
        return "<div class=empty>No claims in this question yet. Include some below or from a claim's page.</div>"
    head = "".join(f"<th>{_src_head(s)}</th>" for s in g.sources)
    rows = []
    for a in g.aspects:
        cells = "".join("<td>" + "".join(_claim_line(r, g.stances.get(r["id"]))
                                         for r in g.cells.get((a["id"], s["id"]), [])) + "</td>" for s in g.sources)
        desc = f"<div class='small muted'>{h(a['description'])}</div>" if a.get("description") else ""
        rows.append(f"<tr><td class=aspect>{h(a['label'])}{desc}</td>{cells}</tr>")
    return (f"<div class=grid><table><tr><th class=aspect>Aspect \\ Source</th>{head}</tr>{''.join(rows)}</table></div>"
            "<p class='small muted'>Marks: <span class=stance-contradicts>⚡</span> contradicts · "
            "<span class=stance-supports>✓</span> supports · <span class=stance-qualifies>~</span> qualifies · = duplicates "
            "(links among this question's claims).</p>")


def matrix_html(m: synopsis.Matrix) -> str:
    if len(m.sources) < 2:
        return "<p class=muted>The matrix needs claims from at least two sources.</p>"
    head = "".join(f"<th title='{h(s['title'])}'>[{s['id']}]</th>" for s in m.sources)
    rows = []
    for a in m.sources:
        tds = []
        for b in m.sources:
            if a["id"] == b["id"]:
                tds.append("<td class=diag>—</td>")
                continue
            c = m.get(a["id"], b["id"])
            if not any(c.values()):
                tds.append("<td class=muted>·</td>")
                continue
            s_, c_ = c["supports"], c["contradicts"]
            cls = "clash" if c_ > s_ else ("agree" if s_ > c_ else ("mixed" if s_ else ""))
            txt = " ".join(f"<span class='stance-{k}' title='{k}'>{v}{STANCE_MARK[k]}</span>"
                           for k, v in c.items() if v)
            tds.append(f"<td class='{cls}'>{txt}</td>")
        rows.append(f"<tr><th>[{a['id']}] {h(a['title'][:40])}</th>{''.join(tds)}</tr>")
    return (f"<table class=matrix><tr><th></th>{head}</tr>{''.join(rows)}</table>"
            "<p class='small muted'>Each cell counts links between the two sources' claims in this question: "
            "⚡ contradicts, ✓ supports, ~ qualifies, = duplicates. Green: more support than conflict; "
            "red: more conflict than support; amber: evenly split.</p>")


def timeline_html(t: list[dict]) -> str:
    if not t:
        return "<p class=muted>Nothing to place on the timeline yet.</p>"
    parts = ["<div class=timeline>"]
    for y in t:
        parts.append(f"<div class=year>{h(y['year']) if y['year'] is not None else 'Undated'}</div>")
        for s in y["sources"]:
            parts.append(f"<div style='margin:0 0 .6rem .3rem'><div class=small>{_src_head(s['source'])}</div>"
                         + "".join(_claim_line(r, note=False) for r in s["claims"]) + "</div>")
    parts.append("</div>")
    return "".join(parts)


def gaps_html(gs: list[synopsis.Gap]) -> str:
    if not gs:
        return "<p class=muted>No gaps found. Every aspect is covered by several linked sources.</p>"
    items = []
    for g in gs:
        link = ""
        if g.kind == "unused_source":
            link = f" <a href='/doc/{g.refs['document_id']}?page={g.refs['pages'][0]}'>open</a>"
        items.append(f"<li><span class='badge gap-{g.kind}'>{h(synopsis.GAP_KINDS[g.kind])}</span> {h(g.message)}{link}</li>")
    return f"<ul class=gaps>{''.join(items)}</ul>"


def question(conn, qid: int, ctx: Ctx) -> str | None:
    q = synopsis.question(conn, qid)
    if q is None:
        return None
    g = synopsis.grid(conn, qid)
    m = synopsis.matrix(conn, qid)
    t = synopsis.timeline(conn, qid)
    gs = synopsis.gaps(conn, qid)
    asp = synopsis.aspects(conn, qid)
    members = synopsis.members(conn, qid, include_excluded=True)
    included = [r for r in members if r["inclusion_status"] == "included"]
    excluded = [r for r in members if r["inclusion_status"] == "excluded"]
    asp_opts = [a["label"] for a in asp]
    back = f"/question/{qid}"

    parts = [f"<p class=small><a href='/questions'>← Questions</a></p><h1>{h(q['title'])}</h1>"]
    if q["description"]:
        parts.append(f"<p>{h(q['description'])}</p>")
    parts.append(f"<div class=stats><span><b>{len(included)}</b>claims</span><span><b>{len(g.sources)}</b>sources</span>"
                 f"<span><b>{len(asp)}</b>aspects</span><span><b>{len(gs)}</b>gaps</span>"
                 + (f"<span>search terms: <code>{h(q['search_terms'])}</code></span>" if q["search_terms"] else "")
                 + "</div>")
    parts.append("<h2>Synopsis</h2>" + grid_html(g))
    parts.append("<h2>Agreement &amp; contradiction</h2>" + matrix_html(m))
    parts.append("<h2>Gaps</h2>" + gaps_html(gs))
    parts.append("<h2>Timeline</h2>" + timeline_html(t))
    parts.append("<h2>Export</h2>" + exports.question_links(qid))

    if ctx.writable:
        parts.append("<h2>Work on this question</h2><div class=cols><div>")
        cands = synopsis.candidates(conn, qid)
        if cands:
            boxes = "".join(
                f"<div class=cand><label><input type=checkbox name=claims value='{c['id']}'>"
                f"<span>#{c['id']} {kind_badge(c['kind'])} {grade_badge(c['grade'])} {h(c['statement'])}"
                f"<span class='small muted'> — {h(c['doc_title'])}, {h(queries.page_ref(conn, c['document_id'], c['page_no']))} · {h(c['why'])}</span>"
                f"</span></label></div>" for c in cands)
            parts.append("<h3>Candidate claims</h3>" + form(ctx, f"/questions/{qid}/include", (
                boxes + "<div class=row>" + select("aspect", asp_opts, None, "Under aspect", blank="(none)")
                + "<label>Note<input name=note></label></div>"), button="Include selected", back=back))
        parts.append("<h3>Include claims by number</h3>" + form(ctx, f"/questions/{qid}/include", (
            "<label>Claim numbers<input name=claims required placeholder='3 7 12' size=12></label>"
            + select("aspect", asp_opts, None, "Aspect", blank="(none / keep)")
            + "<label>Note<input name=note></label>"), cls="inline", button="Include / move", back=back))
        parts.append("</div><div>")
        parts.append("<h3>Add an aspect</h3>" + form(ctx, f"/questions/{qid}/aspect", (
            "<label>Label<input name=label required></label><label>Description<input name=description></label>"),
            cls="inline", button="Add aspect", back=back))
        if included:
            parts.append("<h3>Exclude a claim (kept on record)</h3>" + form(ctx, f"/questions/{qid}/exclude", (
                "<label>Claim<select name=claim>" + options([(r["id"], f"#{r['id']} {r['statement'][:50]}")
                                                             for r in included], blank=None) + "</select></label>"
                "<label>Reason<input name=reason required></label>"), cls="inline", button="Exclude", back=back))
        parts.append("</div></div>")
    if excluded:
        parts.append("<h2>Excluded claims</h2>" + "".join(
            _claim_line(r, note=False) + f"<div class='small muted' style='margin:-.4rem 0 .6rem 1.5rem'>excluded: "
            f"{h(r['inclusion_reason'])}</div>" for r in excluded))
    return page_html(q["title"], "questions", "".join(parts), ctx)
