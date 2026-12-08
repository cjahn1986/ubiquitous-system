"""The Synoptic dashboard: a read-only local web server (standard library only).

Screens: Library (+ document/page viewer), Claims, Entities (+ entity page), Audit log.
Binds to 127.0.0.1 by default; opens the database read-only for every request.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .. import __version__, db, queries
from ..db import CLAIM_KINDS, ENTITY_TYPES, GRADES, STATUSES

PLURAL = {"assertion": "Assertions", "interpretation": "Interpretations", "hypothesis": "Hypotheses"}

CSS = """
:root{--bg:#f7f4ec;--panel:#fffdf7;--ink:#1f1d1a;--muted:#6b665c;--line:#ded8c8;--accent:#7a3b1d;
--ok:#2f6b3a;--warn:#9a6b00;--bad:#a4262c;--mark:#ffe9a8;--chip:#efe9da}
@media (prefers-color-scheme:dark){:root{--bg:#16150f;--panel:#1f1d17;--ink:#ebe6d8;--muted:#a19a88;
--line:#38342a;--accent:#e0915e;--ok:#7cc48a;--warn:#e0b84f;--bad:#f07a7f;--mark:#5a4a12;--chip:#2c2920}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 "Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
header{display:flex;align-items:baseline;gap:2rem;padding:.9rem 2rem;border-bottom:1px solid var(--line);
background:var(--panel);position:sticky;top:0;z-index:2}
header .brand{font-size:1.25rem;letter-spacing:.04em;font-variant:small-caps;color:var(--ink)}
header nav a{margin-right:1.2rem;color:var(--muted);font-variant:small-caps;letter-spacing:.05em}
header nav a.on{color:var(--accent);border-bottom:2px solid var(--accent)}
main{max-width:1200px;margin:0 auto;padding:1.5rem 2rem 4rem}
h1{font-weight:normal;font-size:1.6rem;margin:.2rem 0 1rem}h2{font-weight:normal;font-size:1.15rem;
margin:1.8rem 0 .6rem;border-bottom:1px solid var(--line);padding-bottom:.2rem}
.stats{display:flex;gap:1.6rem;flex-wrap:wrap;color:var(--muted);margin-bottom:1rem;font-size:.9rem}
.stats b{color:var(--ink);font-size:1.15rem;font-weight:normal;margin-right:.25rem}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line)}
th,td{text-align:left;padding:.5rem .7rem;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:normal;color:var(--muted);font-variant:small-caps;letter-spacing:.04em;font-size:.9rem}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
form.filters{display:flex;gap:.6rem;flex-wrap:wrap;align-items:end;margin-bottom:1rem}
form.filters label{display:flex;flex-direction:column;font-size:.8rem;color:var(--muted)}
input,select,button{font:inherit;font-size:.9rem;padding:.3rem .5rem;border:1px solid var(--line);
background:var(--panel);color:var(--ink);border-radius:3px}button{cursor:pointer}
.badge{display:inline-block;font:12px/1.6 ui-monospace,Menlo,Consolas,monospace;padding:0 .4rem;
border-radius:3px;background:var(--chip);color:var(--muted);white-space:nowrap}
.g-A,.g-B{color:var(--ok)}.g-C{color:var(--warn)}.g-D,.g-E{color:var(--bad)}
.k-assertion{color:var(--ink)}.k-interpretation{color:var(--accent)}.k-hypothesis{color:var(--warn);font-style:italic}
.chip{display:inline-block;background:var(--chip);border-radius:10px;padding:0 .55rem;margin:.1rem .2rem .1rem 0;
font-size:.85rem}
blockquote{margin:.3rem 0 0;padding:.1rem 0 .1rem .7rem;border-left:3px solid var(--line);color:var(--muted);
font-style:italic}
tr.contradicted td:first-child{box-shadow:inset 4px 0 0 var(--bad)}
.stance-contradicts{color:var(--bad);font-weight:bold}.stance-supports{color:var(--ok)}
.inactive{opacity:.55}.inactive .statement{text-decoration:line-through}
.pagetext{white-space:pre-wrap;background:var(--panel);border:1px solid var(--line);padding:1.2rem 1.4rem;
font:14px/1.6 ui-monospace,Menlo,Consolas,monospace;max-height:70vh;overflow:auto}
mark{background:var(--mark);color:inherit;padding:0 .1rem}
.pager a,.pager span{display:inline-block;min-width:2rem;text-align:center;margin:0 .15rem .3rem 0;
padding:.1rem .3rem;border:1px solid var(--line);border-radius:3px;background:var(--panel)}
.pager span{background:var(--accent);color:var(--panel);border-color:var(--accent)}
.pager a.ocr{border-style:dashed}.pager a.has{font-weight:bold}
.muted{color:var(--muted)}.small{font-size:.85rem}.empty{padding:2rem;text-align:center;color:var(--muted)}
.cols{display:grid;grid-template-columns:2fr 1fr;gap:2rem}@media(max-width:900px){.cols{grid-template-columns:1fr}}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem;margin:0}dt{color:var(--muted)}dd{margin:0}
footer{color:var(--muted);font-size:.8rem;text-align:center;padding:2rem}
code{font:13px ui-monospace,Menlo,Consolas,monospace}
"""


def h(v) -> str:
    return escape("" if v is None else str(v))


def page_html(title: str, active: str, body: str) -> str:
    nav = "".join(f'<a href="/{k}" class="{"on" if k == active else ""}">{label}</a>'
                  for k, label in (("library", "Library"), ("claims", "Claims"),
                                   ("entities", "Entities"), ("audit", "Audit log")))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)} · Synoptic</title>
<style>{CSS}</style></head><body><header><span class="brand">Synoptic</span><nav>{nav}</nav></header>
<main>{body}</main><footer>Synoptic {__version__} · local, read-only view · data: {h(db.db_path())}
· writes go through <code>syn</code></footer></body></html>"""


def grade_badge(g: str) -> str:
    return f'<span class="badge g-{h(g)}" title="evidence grade">{h(g)}</span>'


def kind_badge(k: str) -> str:
    return f'<span class="badge k-{h(k)}">{h(k)}</span>'


def highlight(text: str, quotes: list[tuple[int, str]]) -> str:
    """Escape page text and wrap each claim's quote in <mark> (best effort, tolerant of spacing)."""
    spans = []
    for cid, q in quotes:
        words = re.findall(r"\w+", q)
        if not words:
            continue
        pat = r"[\W_]*".join(re.escape(w) for w in words)
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            spans.append((m.start(), m.end(), cid))
    spans.sort()
    out, pos = [], 0
    for s, e, cid in spans:
        if s < pos:
            continue
        out.append(h(text[pos:s]))
        out.append(f'<mark id="q{cid}" title="claim #{cid}">{h(text[s:e])}</mark>')
        pos = e
    out.append(h(text[pos:]))
    return "".join(out)


def select(name: str, options, current: str | None, label: str) -> str:
    opts = '<option value="">any</option>' + "".join(
        f'<option{" selected" if current == o else ""}>{h(o)}</option>' for o in options)
    return f'<label>{label}<select name="{name}">{opts}</select></label>'


# ------------------------------------------------------------------ screens

def screen_library(conn, qs) -> str:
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
    return page_html("Library", "library", "".join(body))


def screen_doc(conn, doc_id: int, qs) -> str | None:
    d = queries.document(conn, doc_id)
    if d is None:
        return None
    pages = queries.pages(conn, doc_id)
    try:
        pno = max(1, min(int(qs.get("page", 1)), len(pages)))
    except ValueError:
        pno = 1
    p = next((x for x in pages if x["page_no"] == pno), None)
    pager = "".join(
        f"<span>{x['page_no']}</span>" if x["page_no"] == pno else
        f"<a href='/doc/{doc_id}?page={x['page_no']}' class='{'ocr' if x['method'] == 'ocr' else ''}"
        f"{' has' if x['claim_count'] else ''}' title='{x['method']}, {x['claim_count']} claim(s)'>{x['page_no']}</a>"
        for x in pages)
    cl = [c for c in queries.claims(conn, doc=doc_id) if c["page_no"] == pno]
    method = f"{p['method']}" + (f" · OCR confidence {p['ocr_confidence']}" if p and p["ocr_confidence"] is not None else "")
    text = highlight(p["text"], [(c["id"], c["quote"]) for c in cl if c["status"] == "active"]) if p else ""
    claims_html = "".join(
        f"<div class='{'' if c['status'] == 'active' else 'inactive'}' style='margin-bottom:1rem'>"
        f"<a href='#q{c['id']}'>#{c['id']}</a> {kind_badge(c['kind'])} {grade_badge(c['grade'])} "
        f"<span class='statement'>{h(c['statement'])}</span>"
        f"{'' if c['status'] == 'active' else ' <span class=badge>' + h(c['status']) + '</span>'}</div>"
        for c in cl) or "<p class='muted'>No claims anchored to this page.</p>"
    body = f"""<p class=small><a href="/library">← Library</a></p><h1>{h(d['title'])}</h1>
<dl class=small><dt>Authors</dt><dd>{h(d['authors']) or '—'}</dd><dt>Year</dt><dd>{h(d['year']) or '—'}</dd>
<dt>Kind</dt><dd>{h(d['kind'])}, {d['pages']} page(s)</dd><dt>File</dt><dd><code>{h(d['stored_path'] or '(note)')}</code></dd>
<dt>SHA-256</dt><dd><code>{h(d['sha256'])}</code></dd><dt>Added</dt><dd>{h(d['added_at'])}</dd>
{'<dt>Notes</dt><dd>' + h(d['notes']) + '</dd>' if d['notes'] else ''}</dl>
<h2>Page {pno} <span class="small muted">— extracted via {h(method)}</span></h2>
<div class=pager>{pager}</div>
<div class=cols><div class=pagetext>{text or '<span class=muted>(no text on this page)</span>'}</div>
<div><h2 style="margin-top:0">Claims on this page</h2>{claims_html}</div></div>"""
    return page_html(d["title"], "library", body)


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
        out.append(f"<tr id='c{c['id']}' class='{cls}'><td class=n>{c['id']}</td>"
                   f"<td>{kind_badge(c['kind'])} {grade_badge(c['grade'])} <span class=statement>{h(c['statement'])}</span>"
                   f"<blockquote>“{h(' '.join(c['quote'].split()))}”</blockquote>{status}</td>"
                   f"<td class=small><a href='/doc/{c['document_id']}?page={c['page_no']}#q{c['id']}'>"
                   f"{h(c['doc_title'])}</a><br>p. {c['page_no']}<br><span class=muted>{h(c['created_by'])}, "
                   f"{h(c['created_at'][:10])}</span></td><td>{chips}{rel}</td></tr>")
    out.append("</table>")
    return "".join(out)


def screen_claims(conn, qs) -> str:
    def num(k):
        try:
            return int(qs[k]) if qs.get(k) else None
        except ValueError:
            return None
    if num("id"):
        c = queries.claim(conn, num("id"))
        rows = [dict(c, contradictions=sum(1 for l in queries.claim_links(conn, c["id"])
                                           if l["stance"] == "contradicts"))] if c else []
    else:
        rows = queries.claims(conn, doc=num("doc"), entity=num("entity"), kind=qs.get("kind") or None,
                              grade=qs.get("grade") or None, status=qs.get("status") or None,
                              text=qs.get("q") or None)
    docs = queries.documents(conn)
    doc_opts = '<option value="">any</option>' + "".join(
        f"<option value='{d['id']}'{' selected' if num('doc') == d['id'] else ''}>{h(d['title'][:40])}</option>"
        for d in docs)
    ents = queries.entities(conn)
    ent_opts = '<option value="">any</option>' + "".join(
        f"<option value='{e['id']}'{' selected' if num('entity') == e['id'] else ''}>{h(e['name'])}</option>"
        for e in ents)
    n_contra = sum(1 for r in rows if r["contradictions"])
    form = (f"<form class=filters action='/claims'><label>Text<input name=q value='{h(qs.get('q', ''))}'></label>"
            + select("kind", CLAIM_KINDS, qs.get("kind"), "Kind") + select("grade", GRADES, qs.get("grade"), "Grade")
            + select("status", STATUSES, qs.get("status"), "Status")
            + f"<label>Document<select name=doc>{doc_opts}</select></label>"
            + f"<label>Entity<select name=entity>{ent_opts}</select></label><button>Filter</button>"
            + " <a class=small href='/claims'>clear</a></form>")
    summary = (f"<p class='small muted'>{len(rows)} claim(s)"
               + (f" · <span class=stance-contradicts>{n_contra} in contradiction</span> (red edge)" if n_contra else "")
               + "</p>")
    table = claim_rows(conn, rows) if rows else "<div class=empty>No claims match. Add one with <code>syn claim add</code>.</div>"
    return page_html("Claims", "claims", f"<h1>Claims</h1>{form}{summary}{table}")


def screen_entities(conn, qs) -> str:
    t = qs.get("type") or None
    rows = queries.entities(conn, t)
    form = "<form class=filters action='/entities'>" + select("type", ENTITY_TYPES, t, "Type") + "<button>Filter</button></form>"
    if not rows:
        return page_html("Entities", "entities", f"<h1>Entities</h1>{form}<div class=empty>No entities yet.</div>")
    tr = "".join(f"<tr><td><a href='/entity/{e['id']}'>{h(e['name'])}</a></td><td>{h(e['type'])}</td>"
                 f"<td class=small>{h(e['aliases'])}</td><td class=n>{e['claim_count']}</td>"
                 f"<td class='small muted'>{h((e['description'] or '')[:100])}</td></tr>" for e in rows)
    return page_html("Entities", "entities", f"<h1>Entities</h1>{form}<table><tr><th>Name</th><th>Type</th>"
                     f"<th>Aliases</th><th class=n>Active claims</th><th>Description</th></tr>{tr}</table>")


def screen_entity(conn, eid: int) -> str | None:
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
    if co:
        parts.append("<h2>Appears with</h2>" + "".join(
            f"<a class=chip href='/entity/{x['id']}'>{h(x['name'])} · {x['shared']}</a>" for x in co))
    for kind in CLAIM_KINDS:
        group = [c for c in cl if c["kind"] == kind]
        if group:
            parts.append(f"<h2>{PLURAL[kind]} ({len(group)})</h2>" + claim_rows(conn, group))
    if not cl:
        parts.append("<div class=empty>No claims mention this entity yet.</div>")
    return page_html(e["name"], "entities", "".join(parts))


def screen_audit(conn, qs) -> str:
    rows = queries.audit(conn, 200)
    tr = "".join(f"<tr><td class=n>{r['id']}</td><td class=small>{h(r['ts'])}</td><td>{h(r['actor'])}</td>"
                 f"<td>{h(r['action'])}</td><td class=small>{h(r['target_table'])} #{h(r['target_id'])}</td>"
                 f"<td class='small muted'><code>{h((r['payload'] or '')[:160])}</code></td></tr>" for r in rows)
    return page_html("Audit log", "audit", "<h1>Audit log</h1><p class='small muted'>Append-only record of every "
                     "write made through the gateway (latest 200).</p><table><tr><th class=n>#</th><th>When</th>"
                     f"<th>Actor</th><th>Action</th><th>Target</th><th>Payload</th></tr>{tr}</table>")


# ------------------------------------------------------------------ server

class Handler(BaseHTTPRequestHandler):
    server_version = f"Synoptic/{__version__}"

    def log_message(self, fmt, *args):  # keep the console quiet
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send(self, status: int, body: str, ctype: str = "text/html; charset=utf-8", headers=None):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path.rstrip("/") or "/"
        if path == "/":
            return self._send(302, "", headers={"Location": "/library"})
        try:
            conn = db.connect(self.server.db_path, readonly=True)
        except FileNotFoundError as e:
            return self._send(500, page_html("No database", "", f"<h1>No database</h1><p>{h(e)}</p>"))
        try:
            html = self.route(conn, path, qs)
        except sqlite3.Error as e:
            html = page_html("Error", "", f"<h1>Database error</h1><p>{h(e)}</p>")
            return self._send(500, html)
        finally:
            conn.close()
        if html is None:
            return self._send(404, page_html("Not found", "", "<h1>Not found</h1><p><a href='/library'>Library</a></p>"))
        self._send(200, html)

    def route(self, conn, path, qs):
        if path == "/library":
            return screen_library(conn, qs)
        if path == "/claims":
            return screen_claims(conn, qs)
        if path == "/entities":
            return screen_entities(conn, qs)
        if path == "/audit":
            return screen_audit(conn, qs)
        m = re.fullmatch(r"/doc/(\d+)", path)
        if m:
            return screen_doc(conn, int(m.group(1)), qs)
        m = re.fullmatch(r"/entity/(\d+)", path)
        if m:
            return screen_entity(conn, int(m.group(1)))
        return None


def make_server(host: str = "127.0.0.1", port: int = 8765, db_file=None) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.db_path = db_file or db.db_path()
    srv.daemon_threads = True
    return srv


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    srv = make_server(host, port)
    url = f"http://{host}:{srv.server_address[1]}/"
    print(f"Synoptic dashboard at {url}  (database {srv.db_path}; Ctrl+C to stop)")
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("warning: listening beyond this machine; the library will be visible on your network")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        srv.server_close()
