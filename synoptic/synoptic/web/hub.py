"""The workbench side of the one system (docs/unified-research-system-design.md).

`syn serve` serves Synoptic's dashboard (the record) and, from the same address, the Ubiquitous
System's `tools/` folder, so the Research Hub (the workbench) is at /tools/research/. It also runs the
Hub's sync with the agents (/bridge/, logic in the repo's scripts/hub_bridge.py) and a small JSON API
(/api/) through which the Hub reads the library and sends sources into it.

Safety, on top of the dashboard's own:
  * all of it only when the server is bound to this machine (loopback);
  * /bridge/ and /api/ answer only requests with the header `X-Hub-Bridge: 1` (a header other web pages
    cannot add without the browser asking this server first, which it never allows) and no foreign Origin;
  * every /api/ write also needs the per-session token (`X-Syn-Token`), and goes through the gateway;
  * `syn serve --read-only` refuses every /api/ write.
"""
from __future__ import annotations

import base64
import hmac
import importlib.util
import json
import mimetypes
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from .. import __version__, db, gateway, library, queries

MAX_API_BODY = 200 * 1024 * 1024
TYPES = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8", ".json": "application/json",
         ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8"}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------ where things are

def tools_dir() -> Path | None:
    """The repo's tools/ folder (holding research/index.html), or None when Synoptic runs on its own."""
    env = os.environ.get("SYNOPTIC_TOOLS")
    d = Path(env).expanduser().resolve() if env else Path(__file__).resolve().parents[3] / "tools"
    return d if (d / "research" / "index.html").is_file() else None


def load_sync():
    """The repo's scripts/hub_bridge.py (the hub ⇄ agents sync), loaded as a module, or None."""
    from ..bridge import scripts_dir
    path = scripts_dir() / "hub_bridge.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("synoptic_hub_sync", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    research = os.environ.get("HUB_RESEARCH")
    if research:
        mod.set_research(research)
    return mod


# ------------------------------------------------------------------ static files

def static_file(rel: str) -> tuple[int, bytes, str, dict]:
    """(status, body, content type, extra headers) for a file under tools/; refuses anything outside it."""
    root = tools_dir()
    if root is None:
        return 404, b"The Research Hub is not here (tools/ not found; set SYNOPTIC_TOOLS).", "text/plain", {}
    target = (root / rel).resolve()
    if not target.is_relative_to(root):
        return 404, b"not found", "text/plain", {}
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        return 404, b"not found", "text/plain", {}
    ctype = TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return 200, target.read_bytes(), ctype, {"Cache-Control": "no-cache"}


# ------------------------------------------------------------------ the API

def _year(value) -> int | None:
    if value in (None, ""):
        return None
    m = re.match(r"\s*(-?\d{1,4})\b", str(value))
    return int(m.group(1)) if m else None


def _doc_json(conn, d) -> dict:
    labelled = conn.execute("SELECT count(*) FROM pages WHERE document_id = ? AND label IS NOT NULL",
                            (d["id"],)).fetchone()[0]
    keys = {k: d[k] for k in ("id", "title", "authors", "year", "kind", "pages", "added_at", "notes")}
    return {**keys, "labelled_pages": labelled,
            "claim_count": d["claim_count"] if "claim_count" in d.keys() else None}


def api_get(conn: sqlite3.Connection, path: str, qs: dict, srv) -> dict:
    if path == "/api/session":
        return {"record": "synoptic", "version": __version__, "token": srv.token, "read_only": srv.read_only,
                "actor": srv.actor, "dashboard": "/library"}
    if path == "/api/library":
        return {"documents": [_doc_json(conn, d) for d in queries.documents(conn)]}
    m = re.fullmatch(r"/api/doc/(\d+)", path)
    if m:
        d = queries.document(conn, int(m.group(1)))
        if d is None:
            raise ApiError(404, f"no document {m.group(1)}")
        pages = [{"page_no": p["page_no"], "label": p["label"], "text": p["text"], "method": p["method"]}
                 for p in queries.pages(conn, d["id"])]
        return {"document": _doc_json(conn, d), "pages": pages}
    if path == "/api/search":
        rows = queries.search(conn, qs.get("q", ""), limit=min(int(qs.get("limit") or 50), 200))
        return {"results": [{"document_id": r["document_id"], "page_no": r["page_no"], "title": r["title"],
                             "locator": queries.page_ref(conn, r["document_id"], r["page_no"]),
                             "snippet": r["snippet"]} for r in rows]}
    raise ApiError(404, "unknown endpoint")


def api_send(conn: sqlite3.Connection, body: dict, actor: str) -> dict:
    """Send a source from the Hub into the library: an original file (PDF, image, text) through the
    normal ingest (OCR included), or a text's sections with their citation labels."""
    title = (body.get("title") or "").strip() or None
    meta = dict(title=title, authors=(body.get("authors") or None), year=_year(body.get("year")),
                notes=(body.get("notes") or None), actor=actor)
    if body.get("kind") == "file":
        name = Path(str(body.get("name") or "")).name
        if not name or not re.search(r"\.\w{1,8}$", name):
            raise ApiError(400, "a file needs its name with an extension, e.g. paper.pdf")
        library.kind_for(Path(name))                      # unsupported types fail here, before decoding
        try:
            data = base64.b64decode(body.get("data") or "", validate=True)
        except ValueError:
            raise ApiError(400, "the file data is not valid base64") from None
        if not data:
            raise ApiError(400, "the file is empty")
        with tempfile.TemporaryDirectory(prefix="syn-send-") as tmp:
            path = Path(tmp) / name
            path.write_bytes(data)
            res = library.ingest(conn, path, **meta)
    elif body.get("kind") == "segments":
        segs = body.get("segments")
        if not isinstance(segs, list) or not segs:
            raise ApiError(400, "segments must be a non-empty list of {label, text}")
        if not title:
            raise ApiError(400, "a title is required")
        pairs = []
        for s in segs:
            if not isinstance(s, dict) or not isinstance(s.get("text", ""), str):
                raise ApiError(400, "each segment is {label, text}")
            pairs.append((s.get("label") or "", s.get("text") or ""))
        res = library.add_segmented(conn, pairs, **meta)
    else:
        raise ApiError(400, "kind must be 'file' or 'segments'")
    return {"document_id": res.document_id, "duplicate": res.duplicate, "pages": res.pages,
            "ocr_pages": res.ocr_pages, "warnings": res.warnings}


API_POSTS = {"/api/send": api_send}


# ------------------------------------------------------------------ request plumbing (called by server.Handler)

def guard(handler) -> None:
    """Checks every /bridge/ and /api/ request must pass (the Host check has already run)."""
    srv = handler.server
    if not srv.loopback:
        raise ApiError(403, "The workbench API is only available when Synoptic serves this machine alone.")
    if handler.headers.get("X-Hub-Bridge") != "1":
        raise ApiError(403, "forbidden")
    origin = handler.headers.get("Origin")
    if origin and origin != "null":
        from urllib.parse import urlparse
        o = urlparse(origin)
        if (o.hostname or "") not in ("127.0.0.1", "localhost", "::1") or o.port != srv.server_address[1]:
            raise ApiError(403, "cross-origin requests are refused")


def read_json(handler, limit: int) -> dict:
    n = int(handler.headers.get("Content-Length") or 0)
    if n > limit:
        raise ApiError(413, "request too large")
    try:
        body = json.loads(handler.rfile.read(n) or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ApiError(400, f"not JSON: {e}") from None
    if not isinstance(body, dict):
        raise ApiError(400, "expected a JSON object")
    return body


def handle_get(handler, path: str, qs: dict) -> tuple[int, dict]:
    guard(handler)
    srv = handler.server
    if path.startswith("/bridge/"):
        if srv.hub_sync is None:
            raise ApiError(404, "the hub sync (scripts/hub_bridge.py) is not available")
        if path == "/bridge/status":
            return 200, srv.hub_sync.status()
        raise ApiError(404, "unknown endpoint")
    conn = db.connect(srv.db_path, readonly=True)
    try:
        return 200, api_get(conn, path, qs, srv)
    finally:
        conn.close()


def handle_post(handler, path: str) -> tuple[int, dict]:
    guard(handler)
    srv = handler.server
    if path.startswith("/bridge/"):
        sync = srv.hub_sync
        if sync is None:
            raise ApiError(404, "the hub sync (scripts/hub_bridge.py) is not available")
        body = read_json(handler, sync.MAX_POST)
        if path == "/bridge/export":
            return 200, sync.write_export(body)
        if path == "/bridge/claim":
            return sync.claim(body.get("file", ""))
        if path == "/bridge/ack":
            return sync.ack(body)
        raise ApiError(404, "unknown endpoint")
    action = API_POSTS.get(path)
    if action is None:
        raise ApiError(404, "unknown endpoint")
    if srv.read_only:
        raise ApiError(405, "This server was started read-only (syn serve --read-only).")
    token = handler.headers.get("X-Syn-Token") or ""
    if not hmac.compare_digest(token, srv.token):
        raise ApiError(403, "missing or stale session token")
    body = read_json(handler, MAX_API_BODY)
    conn = db.connect(srv.db_path)
    try:
        return 200, action(conn, body, srv.actor)
    except gateway.GatewayError as e:
        raise ApiError(400, str(e)) from None
    finally:
        conn.close()
