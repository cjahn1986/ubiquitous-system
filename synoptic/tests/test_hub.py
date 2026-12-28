"""The one system (docs/unified-research-system-design.md, Phase 2): citation labels (schema v5), sectioned
texts, and `syn serve` serving the Research Hub, the agent bridge and the workbench API safely."""
import base64
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from synoptic import cite, db, fixtures, gateway, library, provenance, queries
from synoptic.web import hub, server

SECTIONS = [("B1", "Though this Word is true evermore, yet men are as unable to understand it."),
            ("B30", "This world, which is the same for all, no one of gods or men has made."),
            ("B31", "The transformations of Fire are, first of all, sea.")]


# ------------------------------------------------------------------ schema v5 and labels

def test_v4_database_migrates_to_v5_with_data_intact(conn, src):
    fixtures.build_study(conn, src, actor="tester")
    tables = ("documents", "pages", "claims", "claim_links", "questions", "question_claims", "proposals")
    before = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
    fixtures.make_v4_database(conn)
    assert "label" not in {r[1] for r in conn.execute("PRAGMA table_info(pages)")}
    conn.close()
    assert db.ensure_schema() == 4
    c = db.connect()
    assert db.schema_version(c) == db.SCHEMA_VERSION == 5
    assert "label" in {r[1] for r in c.execute("PRAGMA table_info(pages)")}
    for t, n in before.items():
        assert c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == n, t
    assert c.execute("SELECT 1 FROM audit_log WHERE action = 'schema.migrate'").fetchone()
    c.close()


def test_sectioned_text_keeps_labels_and_is_detected_as_duplicate(conn):
    res = library.add_segmented(conn, SECTIONS, title="Heraclitus, fragments (Burnet)", authors="Heraclitus", year=-500)
    assert not res.duplicate and res.pages == 3
    d = queries.document(conn, res.document_id)
    assert d["kind"] == "text" and d["year"] == -500
    assert [p["label"] for p in queries.pages(conn, res.document_id)] == ["B1", "B30", "B31"]
    assert queries.page_ref(conn, res.document_id, 3) == "B31"
    again = library.add_segmented(conn, SECTIONS, title="Heraclitus, fragments (Burnet)")
    assert again.duplicate and again.document_id == res.document_id
    audit = json.loads(conn.execute("SELECT payload FROM audit_log WHERE action = 'document.add' "
                                    "ORDER BY id DESC LIMIT 1").fetchone()[0])
    assert audit["labelled_pages"] == 3


def test_unlabelled_pages_still_cite_as_page_numbers(conn, pdf_doc):
    assert queries.page_ref(conn, pdf_doc, 2) == "p. 2"


def test_bad_labels_are_refused(conn):
    with pytest.raises(gateway.GatewayError, match="unique"):
        library.add_segmented(conn, [("B1", "a"), ("B1", "b")], title="dup labels")
    with pytest.raises(gateway.GatewayError, match="label"):
        library.add_segmented(conn, [("x" * 61, "a")], title="long label")
    with pytest.raises(gateway.GatewayError, match="no sections"):
        library.add_segmented(conn, [("B1", "  ")], title="empty")


def test_empty_sections_keep_page_numbers_in_place(conn):
    res = library.add_segmented(conn, [("", "page one"), ("", ""), ("", "page three")], title="scan with a blank page")
    pages = queries.pages(conn, res.document_id)
    assert [(p["page_no"], p["method"]) for p in pages] == [(1, "text"), (2, "none"), (3, "text")]
    assert queries.page_ref(conn, res.document_id, 3) == "p. 3"


def test_claims_and_provenance_cite_by_label(conn):
    doc = library.add_segmented(conn, SECTIONS, title="Heraclitus, fragments (Burnet)", authors="Heraclitus").document_id
    cid = gateway.add_claim(conn, statement="Fire turns first into sea", kind="assertion", grade="B", document_id=doc,
                            page_no=3, quote="transformations of Fire are, first of all, sea", actor="tester")
    qid = gateway.add_question(conn, "What does Fire become?", aspects=["transformations"], actor="tester")
    gateway.include_claim(conn, qid, cid, aspect="transformations", actor="tester")
    md = provenance.markdown(provenance.build(conn, qid))
    key = cite.citekeys(conn)[doc]
    assert f"[@{key}, B31]" in md
    with pytest.raises(gateway.GatewayError, match="quote not found"):
        gateway.add_claim(conn, statement="x", kind="assertion", grade="B", document_id=doc, page_no=1,
                          quote="transformations of Fire", actor="tester")


# ------------------------------------------------------------------ the server

@pytest.fixture
def app(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("HUB_RESEARCH", str(tmp_path / "research"))
    library.add_segmented(conn, SECTIONS, title="Heraclitus, fragments (Burnet)")

    def start(**kw):
        srv = server.make_server("127.0.0.1", 0, db.db_path(), actor="owner", **kw)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        started.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}", srv
    started = []
    yield start, tmp_path / "research"
    for srv in started:
        srv.shutdown()
        srv.server_close()


def call(url, body=None, headers=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data is not None else "GET"),
                                 headers={**({"Content-Type": "application/json"} if data else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            return r.status, r.headers, raw
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


HUB = {"X-Hub-Bridge": "1"}


def session(base):
    status, _, raw = call(base + "/api/session", headers=HUB)
    assert status == 200
    return json.loads(raw)


def test_serves_the_research_hub_and_links_both_ways(app):
    if hub.tools_dir() is None:
        pytest.skip("not inside the Ubiquitous System repository (no tools/)")
    base, _ = app[0]()
    status, headers, raw = call(base + "/tools/research/")
    assert status == 200 and b"Research Hub" in raw and "Content-Security-Policy" not in headers
    status, headers, _ = call(base + "/tools/research/js/record.js")
    assert status == 200 and headers["Content-Type"].startswith("text/javascript")
    assert call(base + "/tools/../CLAUDE.md")[0] == 404
    assert call(base + "/tools/%2e%2e/CLAUDE.md")[0] == 404
    assert b'href="/tools/research/"' in call(base + "/library")[2]


def test_api_refuses_requests_without_the_hub_header_host_origin_or_token(app):
    base, srv = app[0]()
    assert call(base + "/api/session")[0] == 403
    assert call(base + "/api/session", headers={**HUB, "Host": "evil.example:80"})[0] == 403
    assert call(base + "/api/session", headers={**HUB, "Origin": "https://evil.example"})[0] == 403
    assert call(base + "/bridge/status")[0] == 403
    body = {"kind": "segments", "title": "T", "segments": [{"label": "1", "text": "x"}]}
    assert call(base + "/api/send", body, headers=HUB)[0] == 403
    assert call(base + "/api/send", body, headers={**HUB, "X-Syn-Token": "wrong"})[0] == 403
    assert len(queries.documents(db.connect(readonly=True))) == 1


def test_api_reads_the_library_with_labels(app):
    base, _ = app[0]()
    lib = json.loads(call(base + "/api/library", headers=HUB)[2])["documents"]
    assert len(lib) == 1 and lib[0]["labelled_pages"] == 3
    doc = json.loads(call(base + f"/api/doc/{lib[0]['id']}", headers=HUB)[2])
    assert [p["label"] for p in doc["pages"]] == ["B1", "B30", "B31"]
    hits = json.loads(call(base + "/api/search?q=transformations", headers=HUB)[2])["results"]
    assert hits and hits[0]["locator"] == "B31"
    assert call(base + "/api/doc/999", headers=HUB)[0] == 404


def test_api_sends_sections_and_files_through_the_gateway(app, src):
    base, _ = app[0]()
    tok = {**HUB, "X-Syn-Token": session(base)["token"]}
    body = {"kind": "segments", "title": "John 1 (WEB)", "year": "c. 90", "segments": [
        {"label": "1.1", "text": "In the beginning was the Word."}, {"label": "1.14", "text": "The Word became flesh."}]}
    status, _, raw = call(base + "/api/send", body, headers=tok)
    res = json.loads(raw)
    assert status == 200 and not res["duplicate"] and res["pages"] == 2
    assert json.loads(call(base + "/api/send", body, headers=tok)[2])["duplicate"]
    pdf = fixtures.make_text_pdf(src / "ledger.pdf")
    status, _, raw = call(base + "/api/send", {"kind": "file", "name": "ledger.pdf", "title": "Ledger",
                                               "data": base64.b64encode(pdf.read_bytes()).decode()}, headers=tok)
    f = json.loads(raw)
    assert status == 200 and f["pages"] == 2
    c = db.connect(readonly=True)
    assert queries.document(c, f["document_id"])["kind"] == "pdf"
    assert queries.document(c, res["document_id"])["year"] is None       # "c. 90" is not a year Synoptic accepts
    who = c.execute("SELECT actor FROM audit_log WHERE action = 'document.add' ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert who == "owner"
    assert call(base + "/api/send", {"kind": "file", "name": "x.exe", "data": "AA=="}, headers=tok)[0] == 400
    assert call(base + "/api/send", {"kind": "nope"}, headers=tok)[0] == 400


def test_read_only_server_refuses_api_writes(app):
    base, _ = app[0](read_only=True)
    tok = {**HUB, "X-Syn-Token": session(base)["token"]}
    body = {"kind": "segments", "title": "T", "segments": [{"label": "1", "text": "x"}]}
    assert call(base + "/api/send", body, headers=tok)[0] == 405


def test_agent_bridge_runs_inside_the_server(app):
    start, research = app
    base, srv = start()
    if srv.hub_sync is None:
        pytest.skip("scripts/hub_bridge.py not found")
    srv.hub_sync.QUIET[0] = True
    st = json.loads(call(base + "/bridge/status", headers=HUB)[2])
    assert st["bridge"] == "research-hub" and st["incoming"] == []
    export = {"version": 1, "docs": [{"id": "d1", "title": "A source"}], "nodes": [], "links": [], "trails": [], "data": []}
    assert json.loads(call(base + "/bridge/export", {"export": export, "why": "test"}, headers=HUB)[2])["written"]
    assert json.loads((research / "hub-export.json").read_text())["docs"][0]["title"] == "A source"
    (research / "hub-import-cartographer.json").write_text(json.dumps({"nodes": [{"label": "Logos"}]}))
    time.sleep(srv.hub_sync.SETTLE + 0.3)
    incoming = json.loads(call(base + "/bridge/status", headers=HUB)[2])["incoming"]
    assert [f["file"] for f in incoming] == ["hub-import-cartographer.json"]
    claim = json.loads(call(base + "/bridge/claim", {"file": "hub-import-cartographer.json"}, headers=HUB)[2])
    assert claim["content"]["nodes"][0]["label"] == "Logos"
    assert call(base + "/bridge/ack", {"file": "hub-import-cartographer.json", "token": claim["token"],
                                       "result": "delivered", "merged": {"nodes": {"new": 1, "updated": 0}}}, headers=HUB)[0] == 200
    assert not (research / "hub-import-cartographer.json").exists()
    assert any((research / "bridge" / "delivered").iterdir())
