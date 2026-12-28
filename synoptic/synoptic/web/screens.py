"""Library, document, claims, entities and audit screens (with write forms when writable)."""
from __future__ import annotations

from .. import cite, extraction, queries, synopsis
from ..db import CLAIM_KINDS, CSL_TYPES, ENTITY_TYPES, GRADES, STANCES, STATUSES
from . import exports
from .render import (PLURAL, Ctx, form, grade_badge, h, highlight, kind_badge, options, page_html, select)


def _int(qs, k):
    try:
        return int(qs[k]) if qs.get(k) else None
    except ValueError:
        return None


# ------------------------------------------------------------------ library

def library(conn, ctx: Ctx) -> str:
    qs = ctx.qs
    q = qs.get("q", "")
    st = queries.stats(conn)
    stats = "".join(f"<span><b>{v}</b>{k.replace('_', ' ')}</span>" for k, v in st.items())
    body = [f"<h1>Library</h1><div class='stats'>{stats}</div>",
            f"<form class='filters' action='/library'><label>Full-text search"
            f"<input name='q' value='{h(q)}' size='40' placeholder='words, \"a phrase\", prefix*'></label>"
            f"<button>Search</button></form>"]
    if q:
        rows = queries.search(conn, q)
        body.append(f"<h2>{len(rows)} page(s) match <em>{h(q)}</em></h2>")
        if rows:
            body.append("<table><tr><th>Document</th><th class=n>Page</th><th>Match</th></tr>")
            for r in rows:
                snip = h(" ".join(r["snippet"].split())).replace("[[", "<mark>").replace("]]", "</mark>")
                body.append(f"<tr><td><a href='/doc/{r['document_id']}?page={r['page_no']}'>{h(r['title'])}</a></td>"
                            f"<td class=n>{r['page_no']}</td><td class=small>{snip}</td></tr>")
            body.append("</table>")
    docs = queries.documents(conn)
    body.append("<h2>Documents</h2>")
    if not docs:
        body.append("<div class='empty'>The library is empty. Add files with <code>syn add FILE</code>.</div>")
    else:
        body.append("<table><tr><th>Title</th><th>Authors</th><th class=n>Year</th><th>Kind</th>"
                    "<th class=n>Pages</th><th class=n>OCR'd</th><th class=n>Claims</th><th>Added</th></tr>")
        for d in docs:
            warn = f" <span class='badge g-E' title='pages with no text'>{d['empty_pages']} empty</span>" \
                if d["empty_pages"] else ""
            body.append(f"<tr><td><a href='/doc/{d['id']}'>{h(d['title'])}</a>{warn}</td><td>{h(d['authors'])}</td>"
                        f"<td class=n>{h(d['year'])}</td><td>{h(d['kind'])}</td><td class=n>{d['pages']}</td>"
                        f"<td class=n>{d['ocr_pages']}</td><td class=n><a href='/claims?doc={d['id']}'>"
                        f"{d['claim_count']}</a></td><td class='small muted'>{h(d['added_at'][:10])}</td></tr>")
        body.append("</table>")
        body.append(exports.library_links())
    note_form = form(ctx, "/notes/new", (
        "<label>Title<input name=title required></label>"
        "<label>Note (becomes a one-page document you can anchor hypotheses to)"
        "<textarea name=text required rows=4></textarea></label>"), button="Store note")
    if note_form:
        body.append("<details><summary>Add a research note</summary>" + note_form + "</details>"
                    "<p class='small muted'>Add files from the command line: <code>syn add FILE</code> "
                    "(PDF, image or text; OCR runs automatically).</p>")
    return page_html("Library", "library", "".join(body), ctx)


def claim_form(conn, ctx: Ctx, doc_id: int, page_no: int) -> str:
    qs_opts = [(q["id"], f"#{q['id']} {q['title'][:50]}") for q in synopsis.questions(conn)]
    inner = (
        f"<input type=hidden name=doc value='{doc_id}'><input type=hidden name=page value='{page_no}'>"
        "<label>Quote, verbatim from this page (select text on the left to fill it)"
        "<textarea name=quote required rows=3></textarea></label>"
        "<label>Statement, in your words<textarea name=statement required rows=2></textarea></label>"
        "<div class=row>" + select("kind", CLAIM_KINDS, "assertion", "Kind", blank=None)
        + select("grade", GRADES, "C", "Evidence grade", blank=None) + "</div>"
        "<label>Entities, one per line: Name:type:role (type needed only for new entities)"
        "<textarea name=entities rows=2 placeholder='Mandrake:organism:subject&#10;Dioscorides:person'></textarea></label>"
        + ("<div class=row>" + select("question", qs_opts, None, "Also include in question", blank="—")
           + "<label>Aspect<input name=aspect placeholder='optional, must exist'></label></div>" if qs_opts else ""))
    return form(ctx, "/claims/new", inner, button="Add claim (quote is checked)",
                back=f"/doc/{doc_id}?page={page_no}")


META_INPUTS = (("title", "Title"), ("authors", "Authors (Family, Given; Family, Given)"), ("year", "Year"),
               ("container", "Published in (journal, book, site)"), ("publisher", "Publisher"),
               ("volume", "Volume"), ("issue", "Issue"), ("page_range", "Pages (e.g. 112-130)"),
               ("doi", "DOI"), ("pmid", "PubMed ID"), ("url", "URL"))


def bib_details(d, key: str) -> str:
    """<dt>/<dd> rows for a document's citation key and bibliographic fields."""
    rows = [("Cite as", f"<code>@{h(key)}</code>" + ("" if d["citekey"] else " <span class=muted>(generated)</span>"))]
    if d["csl_type"]:
        rows.append(("Type", h(d["csl_type"])))
    where = ", ".join(x for x in (
        h(d["container"]) if d["container"] else "",
        ("vol. " + h(d["volume"])) if d["volume"] else "", ("no. " + h(d["issue"])) if d["issue"] else "",
        ("pp. " + h(d["page_range"])) if d["page_range"] else "", h(d["publisher"]) if d["publisher"] else "") if x)
    if where:
        rows.append(("Published in", where))
    if d["doi"]:
        rows.append(("DOI", f"<a href='https://doi.org/{h(d['doi'])}' rel='noreferrer'>{h(d['doi'])}</a>"))
    if d["pmid"]:
        rows.append(("PubMed", f"<a href='https://pubmed.ncbi.nlm.nih.gov/{h(d['pmid'])}/' rel='noreferrer'>"
                               f"{h(d['pmid'])}</a>"))
    if d["url"] and d["url"].startswith(("http://", "https://")):
        rows.append(("URL", f"<a href='{h(d['url'])}' rel='noreferrer'>{h(d['url'])}</a>"))
    return "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows)


def meta_form(ctx: Ctx, d, key: str) -> str:
    val = lambda f: h(d[f]) if d[f] is not None else ""  # noqa: E731
    inner = "".join(
        f"<label>{label}<input name={f} value='{val(f)}'" + (" required" if f == "title" else "")
        + (" size=60" if f in ("title", "authors", "url") else "") + "></label>" for f, label in META_INPUTS)
    inner += (select("csl_type", CSL_TYPES, d["csl_type"], "Type (CSL)", blank="—")
              + f"<label>Citation key<input name=citekey value='{val('citekey')}' placeholder='{h(key)}'></label>"
              f"<label>Notes<textarea name=notes rows=2>{val('notes')}</textarea></label>"
              "<p class='small muted'>An empty field is cleared. Every change is written to the audit log as "
              "[old, new]. To fetch metadata by DOI, PMID or title, use <code>syn lookup</code> "
              "(it shows what it will send before sending anything).</p>")
    return form(ctx, f"/docs/{d['id']}/meta", inner, button="Save metadata", back=f"/doc/{d['id']}")


def document(conn, doc_id: int, ctx: Ctx) -> str | None:
    d = queries.document(conn, doc_id)
    if d is None:
        return None
    pages = queries.pages(conn, doc_id)
    pno = max(1, min(_int(ctx.qs, "page") or 1, len(pages)))
    p = next((x for x in pages if x["page_no"] == pno), None)
    pager = "".join(
        f"<span>{x['page_no']}</span>" if x["page_no"] == pno else
        f"<a href='/doc/{doc_id}?page={x['page_no']}' class='{'ocr' if x['method'] == 'ocr' else ''}"
        f"{' has' if x['claim_count'] else ''}' title='{x['method']}, {x['claim_count']} claim(s)'>{x['page_no']}</a>"
        for x in pages)
    cl = [c for c in queries.claims(conn, doc=doc_id) if c["page_no"] == pno]
    method = f"{p['method']}" + (f" · OCR confidence {p['ocr_confidence']}" if p and p["ocr_confidence"] is not None else "")
    pend = [x for x in extraction.proposals(conn, document_id=doc_id) if x["page_no"] == pno]
    text = highlight(p["text"], [(c["id"], c["quote"]) for c in cl if c["status"] == "active"],
                     [(x["id"], x["quote"]) for x in pend]) if p else ""
    pend_html = ""
    if pend:
        pend_html = ("<h3>Pending proposals <span class='small muted'>(dashed underline; not claims yet)</span></h3>"
                     + "".join(f"<div class=small style='margin-bottom:.6rem'><a href='/review#p{x['id']}'>proposal #{x['id']}</a>"
                               f" {kind_badge(x['kind'])} {grade_badge(x['grade'])} {h(x['statement'])}"
                               f" <span class=muted>by {h(x['proposed_by'])}</span></div>" for x in pend))
    claims_html = "".join(
        f"<div class='{'' if c['status'] == 'active' else 'inactive'}' style='margin-bottom:1rem'>"
        f"<a href='/claims?id={c['id']}'>#{c['id']}</a> {kind_badge(c['kind'])} {grade_badge(c['grade'])} "
        f"<span class='statement'>{h(c['statement'])}</span>"
        f"{'' if c['status'] == 'active' else ' <span class=badge>' + h(c['status']) + '</span>'}</div>"
        for c in cl) or "<p class='muted'>No claims anchored to this page.</p>"
    add = claim_form(conn, ctx, doc_id, pno) if p and p["text"].strip() else ""
    key = cite.citekeys(conn).get(doc_id, "")
    mform = meta_form(ctx, d, key)
    mform = f"<details><summary>Edit bibliographic metadata</summary>{mform}</details>" if mform else ""
    body = f"""<p class=small><a href="/library">← Library</a></p><h1>{h(d['title'])}</h1>
<dl class=small><dt>Authors</dt><dd>{h(d['authors']) or '—'}</dd><dt>Year</dt><dd>{h(d['year']) or '—'}</dd>
<dt>Kind</dt><dd>{h(d['kind'])}, {d['pages']} page(s)</dd><dt>File</dt><dd><code>{h(d['stored_path'] or '(note)')}</code></dd>
<dt>SHA-256</dt><dd><code>{h(d['sha256'])}</code></dd><dt>Added</dt><dd>{h(d['added_at'])}</dd>
{bib_details(d, key)}
{'<dt>Notes</dt><dd>' + h(d['notes']) + '</dd>' if d['notes'] else ''}</dl>
{mform}
<h2>Page {pno}{(' — ' + h(p['label'])) if p is not None and p['label'] else ''} <span class="small muted">— extracted via {h(method)}</span></h2>
<div class=pager>{pager}</div>
<div class=cols><div class=pagetext>{text or '<span class=muted>(no text on this page)</span>'}</div>
<div><h3 style="margin-top:0">Claims on this page</h3>{claims_html}{pend_html}
{('<h3>Add a claim</h3>' + add) if add else ''}</div></div>"""
    return page_html(d["title"], "library", body, ctx)


# ------------------------------------------------------------------- claims

def claim_rows(conn, rows) -> str:
    out = ["<table><tr><th class=n>#</th><th>Claim</th><th>Source</th><th>Entities &amp; relations</th></tr>"]
    for c in rows:
        ents = queries.claim_entities(conn, c["id"])
        links = queries.claim_links(conn, c["id"])
        chips = "".join(f"<a class=chip href='/entity/{e['id']}' title='{h(e['type'])}, {h(e['role'])}'>"
                        f"{h(e['name'])}</a>" for e in ents)
        rel = "".join(
            f"<div class=small><span class='stance-{h(l['stance'])}'>"
            f"{h(l['stance'] if l['direction'] == 'out' else l['stance'] + ' (from)')}</span> "
            f"<a href='/claims?id={l['other']}'>#{l['other']}</a> {h(l['other_statement'][:70])}</div>"
            for l in links)
        cls = " ".join(x for x in ("contradicted" if c["contradictions"] else "",
                                   "" if c["status"] == "active" else "inactive") if x)
        status = "" if c["status"] == "active" else (
            f"<div class=small><span class=badge>{h(c['status'])}</span> {h(c['status_reason'])}"
            + (f" → <a href='/claims?id={c['superseded_by']}'>#{c['superseded_by']}</a>" if c["superseded_by"] else "")
            + "</div>")
        out.append(f"<tr id='c{c['id']}' class='{cls}'><td class=n><a href='/claims?id={c['id']}'>{c['id']}</a></td>"
                   f"<td>{kind_badge(c['kind'])} {grade_badge(c['grade'])} <span class=statement>{h(c['statement'])}</span>"
                   f"<blockquote>“{h(' '.join(c['quote'].split()))}”</blockquote>{status}</td>"
                   f"<td class=small><a href='/doc/{c['document_id']}?page={c['page_no']}#q{c['id']}'>"
                   f"{h(c['doc_title'])}</a><br>{h(queries.page_ref(conn, c['document_id'], c['page_no']))}<br><span class=muted>{h(c['created_by'])}, "
                   f"{h(c['created_at'][:10])}</span>{_origin(conn, c['id'])}</td><td>{chips}{rel}</td></tr>")
    out.append("</table>")
    return "".join(out)


def _origin(conn, claim_id: int) -> str:
    o = extraction.claim_origin(conn, claim_id)
    if not o:
        return ""
    edited = f", edited {', '.join(o['edited'])}" if o["edited"] else ""
    return (f"<br><span class=muted title='assisted extraction'>from <a href='/review?status=accepted#p{o['proposal_id']}'>"
            f"proposal #{o['proposal_id']}</a> by {h(o['proposed_by'])}{h(edited)}</span>")


def claim_actions(conn, ctx: Ctx, c) -> str:
    """Forms acting on one claim: link, include in a question, supersede, retract."""
    if not ctx.writable:
        return ""
    cid = c["id"]
    back = f"/claims?id={cid}"
    parts = ["<h2>Act on this claim</h2>"]
    parts.append("<h3>Relate it to another claim</h3>" + form(ctx, "/claims/link", (
        f"<input type=hidden name=a value='{cid}'>"
        f"<label>This claim (#{cid})…{'<select name=stance>' + options(STANCES, blank=None) + '</select>'}</label>"
        "<label>…claim #<input name=b type=number min=1 required style='width:6rem'></label>"
        "<label>Note<input name=note size=30></label>"), cls="inline", button="Link", back=back))
    qs_opts = [(q["id"], f"#{q['id']} {q['title'][:50]}") for q in synopsis.questions(conn)]
    if qs_opts and c["status"] == "active":
        parts.append("<h3>Include it in a question</h3>" + form(ctx, "/questions/include", (
            f"<input type=hidden name=claims value='{cid}'>"
            + select("question", qs_opts, None, "Question", blank=None)
            + "<label>Aspect<input name=aspect placeholder='optional'></label>"
            "<label>Note<input name=note size=24></label>"), cls="inline", button="Include", back=back))
    if c["status"] == "active":
        parts.append("<h3>Supersede or retract (it stays on record)</h3>" + form(ctx, "/claims/supersede", (
            f"<input type=hidden name=a value='{cid}'>"
            "<label>Superseded by claim #<input name=by type=number min=1 required style='width:6rem'></label>"
            "<label>Reason<input name=reason required size=36></label>"), cls="inline", button="Supersede", back=back)
            + form(ctx, "/claims/retract", (
                f"<input type=hidden name=a value='{cid}'>"
                "<label>Reason for retracting<input name=reason required size=40></label>"),
                cls="inline", button="Retract", back=back))
    return "".join(parts)


def claims(conn, ctx: Ctx) -> str:
    qs = ctx.qs
    one = _int(qs, "id")
    if one:
        c = queries.claim(conn, one)
        rows = [dict(c, contradictions=sum(1 for l in queries.claim_links(conn, c["id"])
                                           if l["stance"] == "contradicts"))] if c else []
    else:
        rows = queries.claims(conn, doc=_int(qs, "doc"), entity=_int(qs, "entity"), kind=qs.get("kind") or None,
                              grade=qs.get("grade") or None, status=qs.get("status") or None,
                              text=qs.get("q") or None)
    doc_opts = [(d["id"], d["title"][:40]) for d in queries.documents(conn)]
    ent_opts = [(e["id"], e["name"]) for e in queries.entities(conn)]
    n_contra = sum(1 for r in rows if r["contradictions"])
    filters = (f"<form class=filters action='/claims'><label>Text<input name=q value='{h(qs.get('q', ''))}'></label>"
               + select("kind", CLAIM_KINDS, qs.get("kind"), "Kind") + select("grade", GRADES, qs.get("grade"), "Grade")
               + select("status", STATUSES, qs.get("status"), "Status")
               + select("doc", doc_opts, qs.get("doc"), "Document") + select("entity", ent_opts, qs.get("entity"), "Entity")
               + "<button>Filter</button> <a class=small href='/claims'>clear</a></form>")
    summary = (f"<p class='small muted'>{len(rows)} claim(s)"
               + (f" · <span class=stance-contradicts>{n_contra} in contradiction</span> (red edge)" if n_contra else "")
               + ("" if one else " · click a claim number to act on it") + "</p>")
    table = claim_rows(conn, rows) if rows else \
        "<div class=empty>No claims match. Add one from a document page or with <code>syn claim add</code>.</div>"
    extra = ""
    if one and rows:
        inq = conn.execute("""SELECT q.id, q.title, qc.status FROM question_claims qc JOIN questions q
                              ON q.id = qc.question_id WHERE qc.claim_id = ?""", (one,)).fetchall()
        if inq:
            extra += "<p class=small>In questions: " + ", ".join(
                f"<a href='/question/{r['id']}'>#{r['id']} {h(r['title'])}</a>"
                + (" (excluded)" if r["status"] == "excluded" else "") for r in inq) + "</p>"
        extra += claim_actions(conn, ctx, rows[0])
    return page_html("Claims", "claims", f"<h1>Claims</h1>{filters}{summary}{table}{extra}", ctx)


# ----------------------------------------------------------------- entities

def entities(conn, ctx: Ctx) -> str:
    t = ctx.qs.get("type") or None
    rows = queries.entities(conn, t)
    filt = "<form class=filters action='/entities'>" + select("type", ENTITY_TYPES, t, "Type") + "<button>Filter</button></form>"
    add = form(ctx, "/entities/new", (
        "<div class=row><label>Name<input name=name required></label>"
        + select("type", ENTITY_TYPES, "concept", "Type", blank=None)
        + "<label>Aliases (comma-separated)<input name=aliases></label></div>"
        "<label>Description<input name=description></label>"), button="Add entity")
    add = f"<details><summary>Add an entity</summary>{add}</details>" if add else ""
    if not rows:
        return page_html("Entities", "entities", f"<h1>Entities</h1>{filt}{add}<div class=empty>No entities yet.</div>", ctx)
    tr = "".join(f"<tr><td><a href='/entity/{e['id']}'>{h(e['name'])}</a></td><td>{h(e['type'])}</td>"
                 f"<td class=small>{h(e['aliases'])}</td><td class=n>{e['claim_count']}</td>"
                 f"<td class='small muted'>{h((e['description'] or '')[:100])}</td></tr>" for e in rows)
    return page_html("Entities", "entities", f"<h1>Entities</h1>{filt}{add}<table><tr><th>Name</th><th>Type</th>"
                     f"<th>Aliases</th><th class=n>Active claims</th><th>Description</th></tr>{tr}</table>", ctx)


def entity(conn, eid: int, ctx: Ctx) -> str | None:
    e = queries.entity(conn, eid)
    if e is None:
        return None
    cl = queries.claims(conn, entity=eid)
    co = queries.co_entities(conn, eid)
    parts = [f"<p class=small><a href='/entities'>← Entities</a></p><h1>{h(e['name'])} "
             f"<span class='badge'>{h(e['type'])}</span></h1>"]
    if e["aliases"]:
        parts.append(f"<p class=muted>Also known as: {h(e['aliases'])}</p>")
    if e["description"]:
        parts.append(f"<p>{h(e['description'])}</p>")
    alias = form(ctx, f"/entities/{eid}/alias", "<label>New alias<input name=alias required></label>",
                 cls="inline", button="Add alias")
    if alias:
        parts.append(alias)
    if co:
        parts.append("<h2>Appears with</h2>" + "".join(
            f"<a class=chip href='/entity/{x['id']}'>{h(x['name'])} · {x['shared']}</a>" for x in co))
    for kind in CLAIM_KINDS:
        group = [c for c in cl if c["kind"] == kind]
        if group:
            parts.append(f"<h2>{PLURAL[kind]} ({len(group)})</h2>" + claim_rows(conn, group))
    if not cl:
        parts.append("<div class=empty>No claims mention this entity yet.</div>")
    return page_html(e["name"], "entities", "".join(parts), ctx)


def audit(conn, ctx: Ctx) -> str:
    rows = queries.audit(conn, 200)
    tr = "".join(f"<tr><td class=n>{r['id']}</td><td class=small>{h(r['ts'])}</td><td>{h(r['actor'])}</td>"
                 f"<td>{h(r['action'])}</td><td class=small>{h(r['target_table'])} #{h(r['target_id'])}</td>"
                 f"<td class='small muted'><code>{h((r['payload'] or '')[:160])}</code></td></tr>" for r in rows)
    return page_html("Audit log", "audit", "<h1>Audit log</h1><p class='small muted'>Append-only record of every "
                     "write made through the gateway (latest 200).</p><table><tr><th class=n>#</th><th>When</th>"
                     f"<th>Actor</th><th>Action</th><th>Target</th><th>Payload</th></tr>{tr}</table>", ctx)
