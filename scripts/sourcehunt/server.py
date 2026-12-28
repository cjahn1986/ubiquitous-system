"""Local server for the live research console. Binds to 127.0.0.1 only; nothing is exposed.

GET  /                      the console (tools/source-hunt.html)
GET  /api/sources           connectors and what they cover
GET  /api/runs              saved runs
GET  /api/run/<id>          a run's run.json
GET  /api/events/<id>       Server-Sent Events: the run's live event stream (replays from the start)
GET  /api/raw/<id>/<sha256> a saved raw response, served as inert text (re-check what the source said)
POST /api/hunt              {"query", "also":[], "sources":[], "before", "after", "limit", "verify"} -> {"id"}
POST /api/lead              {"run", "text", "by", "why"} -> note an unverified lead
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .connectors import DEFAULT, FAMILY, INFO
from .core import load_run, read_bytes, reopen
from .hunt import REPO, RUNS, hunt

CONSOLE = os.path.join(REPO, "tools", "source-hunt.html")
RID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
ACTIVE: dict[str, threading.Thread] = {}


class H(BaseHTTPRequestHandler):
    server_version = "SourceHunt/0.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        b = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False) if not isinstance(body, str) else body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def _local(self) -> bool:
        """Only answer requests addressed to this machine (blocks DNS-rebinding pages from reading runs)."""
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "this console only answers http://127.0.0.1"})
        p = self.path.split("?", 1)[0]
        if p in ("/", "/index.html", "/source-hunt.html"):
            return self._send(200, read_bytes(CONSOLE), "text/html; charset=utf-8",
                              {"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "script-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'"})
        if p == "/api/sources":
            return self._send(200, [{"id": k, "name": v[0], "about": v[1], "era": v[2], "family": FAMILY[k], "default": k in DEFAULT}
                                    for k, v in INFO.items()])
        if p == "/api/runs":
            out = []
            if os.path.isdir(RUNS):
                for rid in sorted(os.listdir(RUNS), reverse=True):
                    f = os.path.join(RUNS, rid, "run.json")
                    if RID.match(rid):
                        if os.path.exists(f):
                            try:
                                d = load_run(f)
                                out.append({"id": rid, "query": d["query"], "records": len(d["records"]), "grades": d.get("grades", {}),
                                            "saved": d.get("saved"), "running": rid in ACTIVE})
                            except Exception:
                                pass
                        elif rid in ACTIVE:
                            out.append({"id": rid, "query": "(running)", "records": 0, "running": True})
            return self._send(200, out)
        m = re.match(r"^/api/run/([^/]+)$", p)
        if m and RID.match(m.group(1)):
            f = os.path.join(RUNS, m.group(1), "run.json")
            return self._send(200, read_bytes(f)) if os.path.exists(f) else self._send(404, {"error": "not saved yet"})
        m = re.match(r"^/api/raw/([^/]+)/([^/]+)$", p)
        if m and RID.match(m.group(1)) and SHA.match(m.group(2)):
            f = os.path.join(RUNS, m.group(1), "raw", m.group(2))
            if os.path.exists(f):
                return self._send(200, read_bytes(f), "text/plain; charset=utf-8",
                                  {"Content-Security-Policy": "sandbox", "Content-Disposition": "inline"})
            return self._send(404, {"error": "no such response"})
        m = re.match(r"^/api/events/([^/]+)$", p)
        if m and RID.match(m.group(1)):
            return self._events(m.group(1))
        return self._send(404, {"error": "not found"})

    def _events(self, rid):
        f = os.path.join(RUNS, rid, "events.ndjson")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        pos, idle = 0, 0
        try:
            while True:
                if os.path.exists(f):
                    with open(f, encoding="utf-8") as fh:
                        fh.seek(pos)
                        chunk = fh.read()
                        pos = fh.tell()
                    done = False
                    for ln in chunk.splitlines():
                        if ln.strip():
                            self.wfile.write(f"data: {ln}\n\n".encode())
                            done = done or '"type": "run_done"' in ln
                    self.wfile.flush()
                    if done or (rid not in ACTIVE and os.path.exists(os.path.join(RUNS, rid, "run.json")) and not chunk):
                        self.wfile.write(b"event: end\ndata: {}\n\n")
                        return
                elif rid not in ACTIVE and idle > 40:
                    self.wfile.write(b"event: end\ndata: {}\n\n")
                    return
                idle += 1
                if idle % 30 == 0:
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
                time.sleep(0.25)
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_POST(self):
        if not self._local():
            return self._send(403, {"error": "this console only answers http://127.0.0.1"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            return self._send(413, {"error": "too large"})
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
            return self._send(403, {"error": "cross-origin request refused"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"error": "bad json"})
        if self.path == "/api/hunt":
            q = str(body.get("query") or "").strip()[:300]
            if not q:
                return self._send(400, {"error": "query is empty"})
            if len(ACTIVE) >= 2:
                return self._send(429, {"error": "two hunts are already running"})
            also = [str(a).strip()[:200] for a in (body.get("also") or []) if str(a).strip()][:6]
            srcs = [s for s in (body.get("sources") or DEFAULT) if s in INFO]
            num = lambda k, lo, hi, d=None: max(lo, min(hi, int(body[k]))) if str(body.get(k) or "").lstrip("-").isdigit() else d
            from .core import Run  # noqa
            import datetime
            import hashlib
            rid = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S-") + hashlib.sha1(q.encode()).hexdigest()[:6]

            def go():
                try:
                    hunt(q, sources=srcs, also=also, before=num("before", -3000, 2100), after=num("after", -3000, 2100),
                         limit=num("limit", 1, 100, 25), verify_n=num("verify", 0, 200, 40), run_id=rid)
                finally:
                    ACTIVE.pop(rid, None)
            t = threading.Thread(target=go, daemon=True)
            ACTIVE[rid] = t
            t.start()
            return self._send(200, {"id": rid})
        if self.path == "/api/lead":
            rid = str(body.get("run") or "")
            f = os.path.join(RUNS, rid, "run.json")
            if not RID.match(rid) or not os.path.exists(f):
                return self._send(404, {"error": "no such run"})
            if rid in ACTIVE:
                return self._send(409, {"error": "this hunt is still running; add the lead when it finishes"})
            text = str(body.get("text") or "")[:2000]
            if not text:
                return self._send(400, {"error": "empty lead"})
            run, d = reopen(RUNS, rid)
            run.add_lead(text, by=str(body.get("by") or "you")[:60], why=str(body.get("why") or "")[:500])
            run.save({k: d[k] for k in ("works", "grades", "finished", "queries") if k in d})
            run.close()
            return self._send(200, {"ok": True, "leads": len(run.leads)})
        return self._send(404, {"error": "not found"})


def serve(port=8777):
    os.makedirs(RUNS, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    print(f"Source Hunt console: http://127.0.0.1:{port}   (Ctrl+C to stop; runs saved in {os.path.relpath(RUNS)})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
