"""Phase 2: writing from the dashboard through the gateway, and the safety checks around it."""
import http.client
import json
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from synoptic import db, fixtures, queries, synopsis
from synoptic.web import server


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect)


@pytest.fixture
def app(conn, src):
    st = fixtures.build_study(conn, src, actor="tester")
    srv = server.make_server("127.0.0.1", 0, db.db_path(), actor="dashboard-user")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    yield base, srv, st, conn
    srv.shutdown()
    srv.server_close()


def post(base, path, fields, token, headers=None):
    data = urllib.parse.urlencode({**fields, "csrf": token}, doseq=True).encode()
    req = urllib.request.Request(base + path, data=data, method="POST", headers=headers or {})
    try:
        with opener.open(req, timeout=10) as r:
            return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode()


def test_add_claim_from_page_viewer(app):
    base, srv, st, conn = app
    doc = st["docs"]["herbal"]
    page = get(f"{base}/doc/{doc}?page=1")
    assert 'name="csrf"' in page and srv.token in page and "/static/app.js" in page
    status, headers, _ = post(base, "/claims/new", {
        "doc": doc, "page": 1, "quote": "gathered at night", "statement": "Mandrake was harvested at night.",
        "kind": "assertion", "grade": "D", "entities": "Mandrake\nNight harvest:concept:object",
        "question": st["question"], "aspect": "Who reported it", "back": f"/doc/{doc}?page=1"}, srv.token)
    assert status == 303
    loc = headers["Location"]
    assert loc.startswith(f"/doc/{doc}?page=1&ok=") and "Included" in urllib.parse.unquote(loc)
    row = conn.execute("SELECT * FROM claims ORDER BY id DESC LIMIT 1").fetchone()
    assert row["statement"] == "Mandrake was harvested at night." and row["created_by"] == "dashboard-user"
    assert {e["name"] for e in queries.claim_entities(conn, row["id"])} == {"Mandrake", "Night harvest"}
    log = conn.execute("SELECT actor, action FROM audit_log ORDER BY id DESC LIMIT 2").fetchall()
    assert [tuple(r) for r in log] == [("dashboard-user", "question.included"), ("dashboard-user", "claim.add")]
    # the herbal is no longer an unused source, and "Who reported it" is no longer empty
    kinds = {(g.kind, g.aspect) for g in synopsis.gaps(conn, st["question"])}
    assert ("empty", "Who reported it") not in kinds and ("unused_source", None) not in kinds
    # the flash message shows after the redirect
    assert "verified on the page" in get(base + loc)


def test_fabricated_quote_is_rejected_and_nothing_written(app):
    base, srv, st, conn = app
    before = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    status, _, body = post(base, "/claims/new", {
        "doc": st["docs"]["herbal"], "page": 1, "quote": "mandrake cured all pain", "statement": "Fake.",
        "kind": "assertion", "grade": "A", "back": "/library"}, srv.token)
    assert status == 400 and "quote not found" in body and "Nothing was written" in body
    assert "mandrake cured all pain" in body  # the user's input is shown back
    assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == before


def test_token_host_and_origin_checks(app):
    base, srv, st, conn = app
    fields = {"a": st["claims"]["anaesthetic"], "reason": "x"}
    assert post(base, "/claims/retract", fields, "wrong-token")[0] == 403
    assert post(base, "/claims/retract", fields, srv.token, {"Origin": "http://evil.example"})[0] == 403
    port = srv.server_address[1]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("GET", "/library", headers={"Host": f"evil.example:{port}"})  # DNS rebinding
    assert c.getresponse().status == 403
    c.close()
    assert conn.execute("SELECT status FROM claims WHERE id = ?", (st["claims"]["anaesthetic"],)).fetchone()[0] == "active"
    assert post(base, "/claims/retract", fields, srv.token, {"Origin": base})[0] == 303


def test_claim_actions(app):
    base, srv, st, conn = app
    c = st["claims"]
    page = get(f"{base}/claims?id={c['high_dose']}")
    assert "Act on this claim" in page and "Include it in a question" in page
    assert post(base, "/claims/link", {"a": c["high_dose"], "b": c["anaesthetic"], "stance": "qualifies",
                                       "back": "/claims"}, srv.token)[0] == 303
    assert post(base, "/claims/supersede", {"a": c["high_dose"], "by": c["analgesia"], "reason": "merged"},
                srv.token)[0] == 303
    status, _, body = post(base, "/claims/supersede", {"a": c["high_dose"], "by": c["analgesia"], "reason": "again"},
                           srv.token)
    assert status == 400 and "already superseded" in body
    assert post(base, "/entities/new", {"name": "Scopolamine", "type": "substance", "aliases": "hyoscine, burundanga"},
                srv.token)[0] == 303
    eid = conn.execute("SELECT id FROM entities WHERE name = 'Scopolamine'").fetchone()[0]
    assert post(base, f"/entities/{eid}/alias", {"alias": "Devil's breath"}, srv.token)[0] == 303
    assert "Devil&#x27;s breath" in get(f"{base}/entity/{eid}")
    status, headers, _ = post(base, "/notes/new", {"title": "Idea", "text": "Check Pliny on dosage."}, srv.token)
    assert status == 303 and "document" in urllib.parse.unquote(headers["Location"])


def test_question_forms(app):
    base, srv, st, conn = app
    status, headers, _ = post(base, "/questions/new", {
        "title": "Who traded mandrake?", "aspects": "Price\nRoutes\n", "terms": "traded"}, srv.token)
    assert status == 303 and headers["Location"].startswith("/question/")
    qid = int(headers["Location"].split("/")[2].split("?")[0])
    assert post(base, f"/questions/{qid}/aspect", {"label": "Buyers"}, srv.token)[0] == 303
    page = get(f"{base}/question/{qid}")
    assert "Candidate claims" in page or "Include claims by number" in page
    c = st["claims"]
    status, headers, _ = post(base, f"/questions/{qid}/include",
                              {"claims": [str(c["anaesthetic"]), str(c["analgesia"])], "aspect": "Price"}, srv.token)
    assert status == 303 and "included" in urllib.parse.unquote(headers["Location"])
    assert post(base, "/questions/include", {"question": qid, "claims": str(c["sleep_only"])}, srv.token)[0] == 303
    assert post(base, f"/questions/{qid}/exclude", {"claim": c["analgesia"], "reason": "not about trade"},
                srv.token)[0] == 303
    page = get(f"{base}/question/{qid}")
    assert "Excluded claims" in page and "not about trade" in page
    status, _, body = post(base, f"/questions/{qid}/include", {"claims": "abc"}, srv.token)
    assert status == 400 and "at least one claim number" in body


def test_question_screen_shows_all_views(app):
    base, srv, st, conn = app
    page = get(f"{base}/question/{st['question']}")
    for needle in ("Synopsis", "Agreement &amp; contradiction", "Gaps", "Timeline", "Effect on pain",
                   "A Modern Pharmacology of Mandrake", "class=matrix", "class=timeline", "Unused matching source",
                   "Single source", "1612", "1850", "Undated", "the key qualifier"):
        assert needle in page, needle
    assert "class='mixed'" in page  # ledger ↔ pharmacology: 1 supports, 1 contradicts
    assert "Was mandrake used as a surgical anaesthetic?" in get(f"{base}/questions")


def test_redirects_stay_local(app):
    base, srv, st, conn = app
    status, headers, _ = post(base, "/notes/new", {"title": "x", "text": "y", "back": "https://evil.example/"},
                              srv.token)
    assert status == 303 and headers["Location"].startswith("/library?")
    assert server._with_flash("/doc/1?page=2&ok=old#q3", "new") == "/doc/1?page=2&ok=new#q3"


def test_static_js_and_csp(app):
    base, *_ = app
    with urllib.request.urlopen(base + "/static/app.js", timeout=10) as r:
        assert "textarea[name=quote]" in r.read().decode()
    with urllib.request.urlopen(base + "/library", timeout=10) as r:
        csp = r.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
