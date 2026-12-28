"""The Synoptic dashboard: a local web server (standard library only).

Screens: Library (+ page viewer), Claims, Entities, Questions (+ synopsis), Review, Audit log.
The workbench (web/hub.py): the repo's tools/ under /tools/ (the Research Hub at /tools/research/), the
Hub's sync with the agents under /bridge/ and its JSON API under /api/ (loopback only).
Downloads (Phase 3): references (BibTeX, CSL-JSON), provenance reports and graph exports.
Review (Phase 4): accept (with edits) or reject proposed claims; each decision goes through the gateway.
Reads use a read-only database connection. Writes (Phase 2) are POSTs that go through the
gateway, exactly like `syn` commands, and are refused unless:
  * the Host header is local (blocks DNS-rebinding attacks from web pages), and
  * the form carries this server's random per-session token (blocks cross-site form posts).
`read_only=True` hides every form and refuses every POST.
"""
from __future__ import annotations

import hmac
import json
import re
import secrets
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urlparse

from .. import __version__, db, extraction, gateway, library
from . import exports
from . import hub
from . import questions as qscreens
from . import review as rscreens
from . import screens
from .render import APP_JS, Ctx, h, highlight, page_html  # noqa: F401  (highlight re-exported)

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
MAX_BODY = 1 << 20


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _safe_back(path: str | None, default: str) -> str:
    """Only allow redirects to local paths."""
    if path and path.startswith("/") and not path.startswith("//") and "\\" not in path:
        return path
    return default


def _with_flash(dest: str, msg: str) -> str:
    """dest with ?ok=msg, replacing any earlier flash and keeping the #fragment."""
    u = urlparse(dest)
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k not in ("ok", "err")]
    q.append(("ok", msg))
    return u.path + "?" + urlencode(q, quote_via=quote) + (f"#{u.fragment}" if u.fragment else "")


def _ids(text: str) -> list[int]:
    ids = [int(x) for x in re.findall(r"\d+", text or "")]
    if not ids:
        raise gateway.GatewayError("give at least one claim number")
    return ids


def _required_int(form: dict, key: str) -> int:
    try:
        return int(form.get(key, ""))
    except ValueError:
        raise gateway.GatewayError(f"{key} must be a number") from None


# ------------------------------------------------------------------ write actions
# Each takes (conn, form, actor, match) and returns a success message. All writes go through
# the gateway (or library, which itself calls the gateway).

def act_claim_new(conn, f, actor, _m):
    ents = [gateway.parse_entity_ref(line) for line in (f.get("entities") or "").splitlines() if line.strip()]
    cid = gateway.add_claim(conn, statement=f.get("statement", ""), kind=f.get("kind", ""),
                            grade=f.get("grade", ""), document_id=_required_int(f, "doc"),
                            page_no=_required_int(f, "page"), quote=f.get("quote", ""), entities=ents, actor=actor)
    msg = f"Claim #{cid} added (quote verified on the page)."
    if f.get("question"):
        qid = _required_int(f, "question")
        try:
            gateway.include_claim(conn, qid, cid, aspect=f.get("aspect") or None, actor=actor)
            msg += f" Included in question #{qid}."
        except gateway.GatewayError as e:
            msg += f" Not included in question #{qid}: {e}"
    return msg


def act_claim_link(conn, f, actor, _m):
    a, b = _required_int(f, "a"), _required_int(f, "b")
    gateway.link_claims(conn, a, b, f.get("stance", ""), f.get("note") or None, actor=actor)
    return f"Claim #{a} {f.get('stance')} claim #{b}."


def act_claim_supersede(conn, f, actor, _m):
    a, by = _required_int(f, "a"), _required_int(f, "by")
    gateway.supersede(conn, a, by, f.get("reason", ""), actor=actor)
    return f"Claim #{a} superseded by #{by}."


def act_claim_retract(conn, f, actor, _m):
    a = _required_int(f, "a")
    gateway.retract(conn, a, f.get("reason", ""), actor=actor)
    return f"Claim #{a} retracted (kept on record)."


def act_entity_new(conn, f, actor, _m):
    aliases = [a for a in (f.get("aliases") or "").split(",") if a.strip()]
    eid = gateway.add_entity(conn, f.get("name", ""), f.get("type", ""), description=f.get("description") or None,
                             aliases=aliases, actor=actor)
    return f"Entity #{eid} {f.get('name')} added."


def act_entity_alias(conn, f, actor, m):
    gateway.add_alias(conn, int(m.group(1)), f.get("alias", ""), actor=actor)
    return f"Alias “{f.get('alias')}” added."


def act_note_new(conn, f, actor, _m):
    r = library.add_note(conn, f.get("text", ""), title=(f.get("title") or "").strip() or "Untitled note", actor=actor)
    return (f"That note is already stored as document #{r.document_id}." if r.duplicate
            else f"Note stored as document #{r.document_id}; anchor hypotheses to it.")


def act_question_new(conn, f, actor, _m):
    aspects = [a for a in (f.get("aspects") or "").splitlines() if a.strip()]
    qid = gateway.add_question(conn, f.get("title", ""), description=f.get("description") or None,
                               search_terms=f.get("terms") or None, aspects=aspects, actor=actor)
    return f"Question #{qid} opened.", f"/question/{qid}"


def act_question_aspect(conn, f, actor, m):
    gateway.add_aspect(conn, int(m.group(1)), f.get("label", ""), description=f.get("description") or None,
                       actor=actor)
    return f"Aspect “{f.get('label')}” added."


def _include(conn, qid, f, actor):
    results = {cid: gateway.include_claim(conn, qid, cid, aspect=f.get("aspect") or None,
                                          note=f.get("note") or None, actor=actor) for cid in _ids(f.get("claims"))}
    return "; ".join(f"#{c} {r}" for c, r in results.items()) + f" (question #{qid})."


def act_question_include(conn, f, actor, m):
    return _include(conn, int(m.group(1)), f, actor)


def act_question_include_from_claim(conn, f, actor, _m):
    return _include(conn, _required_int(f, "question"), f, actor)


def act_document_meta(conn, f, actor, m):
    doc_id = int(m.group(1))
    fields = {k: f[k] for k in gateway.META_FIELDS if isinstance(f.get(k), str)}
    changes = gateway.set_document_meta(conn, doc_id, fields, source="manual", actor=actor)
    if not changes:
        return f"Document #{doc_id}: nothing changed."
    return f"Document #{doc_id}: saved {', '.join(changes)}."


def act_question_exclude(conn, f, actor, m):
    qid, cid = int(m.group(1)), _required_int(f, "claim")
    gateway.exclude_claim(conn, qid, cid, f.get("reason", ""), actor=actor)
    return f"Claim #{cid} excluded from question #{qid} (kept on record)."


POST_ROUTES = [
    (r"/claims/new", act_claim_new),
    (r"/claims/link", act_claim_link),
    (r"/claims/supersede", act_claim_supersede),
    (r"/claims/retract", act_claim_retract),
    (r"/entities/new", act_entity_new),
    (r"/entities/(\d+)/alias", act_entity_alias),
    (r"/notes/new", act_note_new),
    (r"/docs/(\d+)/meta", act_document_meta),
    (r"/questions/new", act_question_new),
    (r"/questions/include", act_question_include_from_claim),
    (r"/questions/(\d+)/aspect", act_question_aspect),
    (r"/questions/(\d+)/include", act_question_include),
    (r"/questions/(\d+)/exclude", act_question_exclude),
    (r"/proposals/(\d+)/accept", rscreens.act_accept),
    (r"/proposals/(\d+)/reject", rscreens.act_reject),
    (r"/proposals/bulk", rscreens.act_bulk),
]


# ------------------------------------------------------------------ handler

class Handler(BaseHTTPRequestHandler):
    server_version = f"Synoptic/{__version__}"

    def log_message(self, fmt, *args):  # keep the console quiet
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    # ---- plumbing
    def _send(self, status: int, body: str, ctype: str = "text/html; charset=utf-8", headers=None):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                         "script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _send_bytes(self, status: int, data: bytes, ctype: str, headers=None):
        """For the workbench's static files: no dashboard CSP (the Hub runs its own scripts and lookups)."""
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, status: int, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8",
                   headers={"Cache-Control": "no-store"})

    def _workbench_get(self, url) -> bool:
        """Serve /tools/, /bridge/ and /api/ GETs. Returns False for anything else."""
        raw = url.path
        if raw == "/tools" or raw.startswith("/tools/"):
            if not self.server.loopback:
                self._send(403, page_html("Refused", "", "<h1>Refused</h1><p>The workbench is only served to this machine.</p>"))
                return True
            rel = unquote(raw[len("/tools/"):]) if raw.startswith("/tools/") else ""
            root = hub.tools_dir()
            if raw == "/tools" or (root and rel and not raw.endswith("/") and (root / rel).is_dir()):
                self._send(301, "", headers={"Location": raw + "/" + (f"?{url.query}" if url.query else "")})
                return True
            status, body, ctype, headers = hub.static_file(rel)
            self._send_bytes(status, body, ctype, headers)
            return True
        if raw.startswith("/bridge/") or raw.startswith("/api/"):
            try:
                status, obj = hub.handle_get(self, raw.rstrip("/"), {k: v[0] for k, v in parse_qs(url.query).items()})
            except hub.ApiError as e:
                status, obj = e.status, {"error": str(e)}
            self._json(status, obj)
            return True
        return False

    def _check_host(self):
        """Refuse requests whose Host is not this machine (DNS rebinding), when bound to loopback."""
        if not self.server.loopback:
            return
        host = (self.headers.get("Host") or "").strip().lower()
        name = host.rsplit(":", 1)[0].strip("[]") if not host.startswith("[") else host[1:host.find("]")]
        if name not in LOOPBACK:
            raise Refused(403, "Requests must address this machine (127.0.0.1 or localhost).")

    def _check_origin(self):
        origin = self.headers.get("Origin")
        if origin and origin != "null" and self.server.loopback:
            o = urlparse(origin)
            if (o.hostname or "") not in LOOPBACK or o.port != self.server.server_address[1]:
                raise Refused(403, "Cross-origin form submissions are refused.")

    def _ctx(self, qs: dict, path: str) -> Ctx:
        flash = None
        if qs.get("ok"):
            flash = ("ok", qs["ok"])
        elif qs.get("err"):
            flash = ("err", qs["err"])
        return Ctx(writable=not self.server.read_only, token=self.server.token, path=path, flash=flash, qs=qs)

    def _refused(self, e: Refused):
        self._send(e.status, page_html("Refused", "", f"<h1>Refused</h1><p>{h(e)}</p>"))

    # ---- GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self._check_host()
        except Refused as e:
            return self._refused(e)
        url = urlparse(self.path)
        if self._workbench_get(url):
            return
        qs = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path.rstrip("/") or "/"
        if path == "/":
            return self._send(302, "", headers={"Location": "/library"})
        if path == "/static/app.js":
            return self._send(200, APP_JS, "text/javascript; charset=utf-8")
        try:
            conn = db.connect(self.server.db_path, readonly=True)
        except FileNotFoundError as e:
            return self._send(500, page_html("No database", "", f"<h1>No database</h1><p>{h(e)}</p>"))
        try:
            download = self.download(conn, path)
            if download is not None:
                name, ctype, body = download
                return self._send(200, body, ctype, headers={
                    "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
            ctx = self._ctx(qs, self.path)
            ctx.pending = extraction.pending_count(conn)
            html = self.route(conn, path, ctx)
        except sqlite3.Error as e:
            return self._send(500, page_html("Error", "", f"<h1>Database error</h1><p>{h(e)}</p>"))
        finally:
            conn.close()
        if html is None:
            return self._send(404, page_html("Not found", "", "<h1>Not found</h1><p><a href='/library'>Library</a></p>"))
        self._send(200, html)

    def download(self, conn, path):
        m = re.fullmatch(r"/library/export/([\w.-]+)", path)
        if m:
            return exports.library_file(conn, m.group(1))
        m = re.fullmatch(r"/question/(\d+)/export/([\w.-]+)", path)
        if m:
            return exports.question_file(conn, int(m.group(1)), m.group(2))
        return None

    def route(self, conn, path, ctx):
        simple = {"/library": screens.library, "/claims": screens.claims, "/entities": screens.entities,
                  "/questions": qscreens.questions, "/review": rscreens.review, "/audit": screens.audit}
        if path in simple:
            return simple[path](conn, ctx)
        for pattern, fn in ((r"/doc/(\d+)", screens.document), (r"/entity/(\d+)", screens.entity),
                            (r"/question/(\d+)", qscreens.question)):
            m = re.fullmatch(pattern, path)
            if m:
                return fn(conn, int(m.group(1)), ctx)
        return None

    # ---- POST
    def do_POST(self):
        wpath = urlparse(self.path).path.rstrip("/")
        if wpath.startswith("/bridge/") or wpath.startswith("/api/"):
            try:
                self._check_host()
                status, obj = hub.handle_post(self, wpath)
            except Refused as e:
                status, obj = e.status, {"error": str(e)}
            except hub.ApiError as e:
                status, obj = e.status, {"error": str(e)}
            return self._json(status, obj)
        try:
            self._check_host()
            if self.server.read_only:
                raise Refused(405, "This dashboard was started read-only (syn serve --read-only).")
            self._check_origin()
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise Refused(413, "Form too large.")
            form = {k: v if len(v) > 1 else v[0]
                    for k, v in parse_qs(self.rfile.read(length).decode("utf-8", "replace"),
                                         keep_blank_values=True).items()}
            if isinstance(form.get("claims"), list):  # several checkboxes
                form["claims"] = " ".join(form["claims"])
            token = form.get("csrf") if isinstance(form.get("csrf"), str) else ""
            if not hmac.compare_digest(token, self.server.token):
                raise Refused(403, "Missing or stale form token. Reload the page and try again.")
        except Refused as e:
            return self._refused(e)

        path = urlparse(self.path).path.rstrip("/")
        for pattern, action in POST_ROUTES:
            m = re.fullmatch(pattern, path)
            if m:
                break
        else:
            return self._send(404, page_html("Not found", "", "<h1>Not found</h1>"))

        back = _safe_back(form.get("back"), "/library")
        conn = db.connect(self.server.db_path)
        try:
            result = action(conn, form, self.server.actor, m)
        except (gateway.GatewayError, sqlite3.DatabaseError) as e:
            return self._send(400, self._rejected_page(str(e), form, back))
        finally:
            conn.close()
        msg, dest = result if isinstance(result, tuple) else (result, back)
        self._send(303, "", headers={"Location": _with_flash(_safe_back(dest, back), msg)})

    def _rejected_page(self, message: str, form: dict, back: str) -> str:
        shown = "".join(f"<dt>{h(k)}</dt><dd>{h(v)}</dd>" for k, v in form.items()
                        if k not in ("csrf", "back") and v)
        body = (f"<h1>Rejected by the gateway</h1><div class='flash err'>{h(message)}</div>"
                "<p>Nothing was written. Your input:</p>"
                f"<dl class=small>{shown}</dl><p><a href='{h(back)}'>← Back</a> "
                "<span class='small muted'>(your browser's Back button keeps what you typed)</span></p>")
        return page_html("Rejected", "", body)


def make_server(host: str = "127.0.0.1", port: int = 8765, db_file=None, *, read_only: bool = False,
                actor: str | None = None) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.db_path = db_file or db.db_path()
    srv.daemon_threads = True
    srv.read_only = read_only
    srv.token = secrets.token_urlsafe(32)
    srv.actor = gateway.resolve_actor(actor)
    srv.loopback = host in LOOPBACK
    srv.hub_sync = hub.load_sync() if srv.loopback and hub.tools_dir() else None
    return srv


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False, read_only: bool = False,
          actor: str | None = None) -> None:
    srv = make_server(host, port, read_only=read_only, actor=actor)
    shown = host if ":" not in host else f"[{host}]"
    url = f"http://{shown}:{srv.server_address[1]}/"
    mode = "read-only" if read_only else f"writes as '{srv.actor}' through the gateway"
    print(f"Synoptic dashboard at {url}  ({mode}; database {srv.db_path}; Ctrl+C to stop)")
    if srv.loopback and hub.tools_dir():
        sync = "the hub ⇄ agents sync is on" if srv.hub_sync else "no agent sync (scripts/hub_bridge.py not found)"
        print(f"Research Hub (the workbench) at {url}tools/research/  ({sync})")
    if not srv.loopback:
        print("warning: listening beyond this machine; the library will be visible on your network")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        srv.server_close()
