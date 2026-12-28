"""Core of Source Hunt: fetching with provenance, the Record type, and the run ledger.

THE NEVER-FABRICATE RULE, IN CODE
---------------------------------
A Record can only be built from bytes this program fetched itself. ``Run.fetch()`` saves every
raw response under ``raw/<sha256>`` and returns a ``Fetched`` object; ``Run.add_record()``
refuses any record whose provenance hash is not in the run's fetch ledger, and refuses records
whose title cannot be found in those raw bytes. There is no code path that turns typed-in or
model-generated text into a source. Unverifiable things go to ``leads`` and are never counted.

Anyone can re-check a run: ``sourcehunt.py audit RUN`` re-reads every saved response and
confirms every record's title and year are really in it, and every record links back to the
public request URL so an outside party can repeat the request.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

MAX_RETRY_AFTER = 45.0   # seconds; a server asking for longer gets an honest error instead of a stalled hunt
UA = "ubiquitous-system-sourcehunt/0.1 (+https://github.com/cjahn1986/ubiquitous-system; research tool)"
KINDS = ["book", "article", "preprint", "thesis", "report", "newspaper", "manuscript", "map", "image",
         "audio", "video", "dataset", "software", "patent", "web", "other"]
GREY = {"thesis", "report", "newspaper", "manuscript", "map", "audio", "video", "dataset", "patent", "image"}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(s: str) -> str:
    """Lower-case, strip accents and punctuation: for matching titles, never for display."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = re.sub(r"</?[a-z][^<>]{0,200}>", " ", s)   # real tags such as <i> (a stray "<" must not eat text)
    s = re.sub(r"&[a-z]+;|&#\d+;", " ", s)  # html entities
    return re.sub(r"[\W_]+", " ", s).strip()   # keeps letters of EVERY script (Greek, Cyrillic, CJK...)


def year_of(v) -> int | None:
    """First plausible 3-4 digit year in a value (int, '1789-01-01', '[ca. 1650]', ...)."""
    if v is None:
        return None
    if isinstance(v, int):
        return v if -3000 < v < 2100 else None
    m = re.search(r"(?<!\d)(\d{3,4})(?!\d)", str(v))
    if not m:
        return None
    y = int(m.group(1))
    return y if 500 <= y <= datetime.now().year + 1 else None


@dataclass
class Provenance:
    connector: str
    request_url: str          # public URL anyone can repeat
    http_status: int
    retrieved_at: str
    response_sha256: str      # name of the saved raw response
    raw_path: str             # relative to the run folder


@dataclass
class Record:
    uid: str                  # "<connector>:<native id>"
    title: str
    kind: str
    year: int | None
    provenance: Provenance
    creators: list = field(default_factory=list)
    date: str = ""            # the date string as the source gave it
    language: str = ""
    venue: str = ""
    url: str = ""             # landing page
    access_url: str = ""      # file / full text when the source gives one
    identifiers: dict = field(default_factory=dict)   # doi, ia, oclc, isbn, arxiv, pmid, pmcid, osti, ...
    cited_by: int | None = None
    retracted: bool | None = None
    snippet: str = ""
    found_by: list = field(default_factory=list)      # connectors that independently returned this work
    cluster: str = ""
    scores: dict = field(default_factory=dict)
    checks: list = field(default_factory=list)
    grade: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class Fetched:
    url: str
    status: int
    body: bytes
    sha256: str
    raw_path: str
    retrieved_at: str
    ms: int

    def json(self):
        return json.loads(self.body.decode("utf-8", "replace"))

    def text(self):
        return self.body.decode("utf-8", "replace")


class FetchError(Exception):
    pass


class Run:
    """One hunt: its folder, its fetch ledger, its records and its live event stream."""

    def __init__(self, root: str, query: str, params: dict | None = None, run_id: str | None = None):
        self.id = run_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + hashlib.sha1(query.encode()).hexdigest()[:6]
        self.dir = os.path.join(root, self.id)
        os.makedirs(os.path.join(self.dir, "raw"), exist_ok=True)
        self.query = query
        self.params = params or {}
        self.records: dict[str, Record] = {}
        self.leads: list = []
        self.ledger: dict[str, dict] = {}       # sha256 -> {url, status, retrieved_at, raw_path}
        self.rejected: list = []
        self.edges: list = []                   # citation links walked by chain.py: {from, to, via, rel}
        self.keep: dict = {}                    # other saved sections carried across re-opens (sent, comparisons...)
        self._lock = threading.Lock()
        self._host_last: dict[str, float] = {}
        self._hay: dict[str, str] = {}
        self._ev = open(os.path.join(self.dir, "events.ndjson"), "a", encoding="utf-8")
        self.started = now_iso()
        self.listeners = []

    # ---- live events -------------------------------------------------------------------
    def emit(self, type_: str, **data):
        ev = {"t": now_iso(), "type": type_, **data}
        with self._lock:
            self._ev.write(json.dumps(ev, ensure_ascii=False) + "\n")
            self._ev.flush()
        for f in self.listeners:
            try:
                f(ev)
            except Exception:
                pass
        return ev

    # ---- fetching with provenance -------------------------------------------------------
    def fetch(self, url: str, connector: str, accept: str = "application/json", timeout: int = 30,
              min_gap: float = 1.0, tries: int = 3) -> Fetched:
        parts = urllib.parse.urlsplit(url)
        host = parts.netloc
        if parts.scheme not in ("http", "https") or not host:
            # never file://, ftp://, data: ... : a source must come from the web, and a record's link
            # (which comes from outside) must never make this program read a local file
            self.emit("http_error", connector=connector, url=url[:300], status=0)
            raise FetchError(f"refused: only http(s) web addresses can be fetched, not {parts.scheme or 'this'}:")
        for k in range(tries):
            with self._lock:                        # be polite: at most one request per host per min_gap
                wait = self._host_last.get(host, 0) + min_gap - time.time()
                self._host_last[host] = time.time() + max(0, wait)
            if wait > 0:
                time.sleep(wait)
            t0 = time.time()
            self.emit("request", connector=connector, url=url)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    body, status = r.read(), r.status
            except urllib.error.HTTPError as e:
                status, body = e.code, e.read() if hasattr(e, "read") else b""
                if status in (429, 500, 502, 503, 504) and k < tries - 1:
                    # honour the server's Retry-After (seconds), capped; hold the whole host back meanwhile
                    try:
                        ra = float((e.headers or {}).get("Retry-After") or 0)
                    except (TypeError, ValueError):
                        ra = 0.0
                    pause = min(max(ra, 2.0 * (k + 1)), MAX_RETRY_AFTER)
                    with self._lock:
                        self._host_last[host] = max(self._host_last.get(host, 0), time.time() + pause)
                    self.emit("retry", connector=connector, url=url, status=status, wait=round(pause, 1))
                    time.sleep(pause)
                    continue
                self.emit("http_error", connector=connector, url=url, status=status)
                raise FetchError(f"HTTP {status} from {host}")
            except Exception as e:  # timeouts, DNS, proxy refusals
                if k < tries - 1:
                    self.emit("retry", connector=connector, url=url, status=0, error=str(e)[:120])
                    time.sleep(2 * (k + 1))
                    continue
                self.emit("net_error", connector=connector, url=url, error=str(e)[:160])
                raise FetchError(f"{type(e).__name__}: {str(e)[:120]}")
            sha = hashlib.sha256(body).hexdigest()
            rel = os.path.join("raw", sha)
            p = os.path.join(self.dir, rel)
            if not os.path.exists(p):
                with open(p, "wb") as fh:
                    fh.write(body)
            ms = int((time.time() - t0) * 1000)
            f = Fetched(url, status, body, sha, rel, now_iso(), ms)
            with self._lock:
                self.ledger[sha] = {"url": url, "status": status, "retrieved_at": f.retrieved_at, "raw_path": rel,
                                    "bytes": len(body), "connector": connector}
            self.emit("response", connector=connector, url=url, status=status, bytes=len(body), ms=ms, sha256=sha)
            return f
        raise FetchError("unreachable")

    def prov(self, f: Fetched, connector: str) -> Provenance:
        return Provenance(connector, f.url, f.status, f.retrieved_at, f.sha256, f.raw_path)

    # ---- admitting records ---------------------------------------------------------------
    def add_record(self, rec: Record) -> Record | None:
        """Admit a record only if it is backed by a saved response that really contains it."""
        why = self.check_backing(rec)
        if why:
            self.rejected.append({"uid": rec.uid, "title": rec.title[:200], "reason": why})
            self.emit("rejected", uid=rec.uid, reason=why)
            return None
        if rec.kind not in KINDS:
            rec.kind = "other"
        rec.found_by = sorted(set(rec.found_by or [rec.provenance.connector]))
        with self._lock:
            old = self.records.get(rec.uid)
            if old:
                return old
            self.records[rec.uid] = rec
        self.emit("record", uid=rec.uid, title=rec.title[:300], year=rec.year, kind=rec.kind,
                  connector=rec.provenance.connector, cited_by=rec.cited_by)
        return rec

    def check_backing(self, rec: Record) -> str:
        p = rec.provenance
        if not isinstance(p, Provenance) or p.response_sha256 not in self.ledger:
            return "no fetched response backs this record (never-fabricate rule)"
        if not rec.title or not norm(rec.title):
            return "no title"
        if not title_in_raw(rec.title, hay=self.hay(p.response_sha256)):
            return "title not found in the saved response"
        return ""

    def hay(self, sha: str) -> str:
        with self._lock:
            h = self._hay.get(sha)
        if h is None:
            raw = read_bytes(os.path.join(self.dir, "raw", sha)).decode("utf-8", "replace")
            h = searchable(raw)
            with self._lock:
                self._hay[sha] = h
        return h

    def add_lead(self, text: str, by: str, why: str = ""):
        """A lead is a pointer someone suggested (an agent, the user). It is NEVER a source."""
        lead = {"t": now_iso(), "text": text[:2000], "by": by, "why": why[:500], "status": "unverified lead"}
        self.leads.append(lead)
        self.emit("lead", **lead)
        return lead

    # ---- saving --------------------------------------------------------------------------
    def save(self, extra: dict | None = None):
        out = {"id": self.id, "query": self.query, "params": self.params, "started": self.started, "saved": now_iso(),
               "records": [r.to_dict() for r in self.records.values()], "leads": self.leads,
               "rejected": self.rejected, "ledger": self.ledger, "edges": self.edges, **self.keep, **(extra or {})}
        tmp = os.path.join(self.dir, "run.json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(self.dir, "run.json"))
        return out

    def close(self):
        try:
            self._ev.close()
        except Exception:
            pass


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def write_bytes(path: str, data: bytes):
    with open(path, "wb") as fh:
        fh.write(data)


def searchable(raw: str) -> str:
    """Normalized text of a saved response: every JSON string value, or the unescaped XML/HTML."""
    import html
    try:
        obj, parts = json.loads(raw), []

        def walk(o):
            if isinstance(o, str):
                parts.append(o)
            elif isinstance(o, (int, float)) and not isinstance(o, bool):
                parts.append(str(o))
            elif isinstance(o, dict):
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(obj)
        return " | ".join(norm(html.unescape(p)) for p in parts)
    except Exception:
        return norm(html.unescape(raw))


def title_in_raw(title: str, raw: str = "", hay: str | None = None) -> bool:
    t = norm(title)
    if not t:
        return False
    hay = searchable(raw) if hay is None else hay
    if t in hay:
        return True
    words = t.split()
    # long titles: accept when the first 8 normalized words appear in order (sources truncate titles)
    return len(words) >= 8 and " ".join(words[:8]) in hay


CORE_KEYS = {"id", "query", "params", "started", "saved", "records", "leads", "rejected", "ledger", "edges"}


def reopen(root: str, run_id: str):
    """Load a saved run back into a live Run (ledger, records, leads, edges...) so more can be added
    to it. New fetches append to the same ledger; nothing already saved is changed."""
    data = load_run(os.path.join(root, run_id))
    run = Run(root, data["query"], data.get("params") or {}, run_id=run_id)
    run.started = data.get("started", run.started)
    run.ledger.update(data.get("ledger") or {})
    for r in data.get("records", []):
        r = dict(r)
        p = Provenance(**r.pop("provenance"))
        run.records[r["uid"]] = Record(provenance=p, **r)
    run.leads = list(data.get("leads") or [])
    run.rejected = list(data.get("rejected") or [])
    run.edges = list(data.get("edges") or [])
    run.keep = {k: v for k, v in data.items() if k not in CORE_KEYS and k not in
                ("works", "grades", "finished", "queries")}
    return run, data


def load_run(path: str) -> dict:
    p = path if path.endswith(".json") else os.path.join(path, "run.json")
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)
