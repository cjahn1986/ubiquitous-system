"""Phase 4 dashboard: the Review screen accepts (with edits) and rejects through the gateway."""
import json
import threading
import urllib.parse

import pytest

from synoptic import db, extraction, fixtures, gateway
from synoptic.web import server

from test_web_write import get, post


@pytest.fixture
def app(conn, src):
    st = fixtures.build_study(conn, src, actor="tester")
    led = st["docs"]["ledger"]
    res = gateway.propose_many(conn, [
        {"page": 2, "quote": "The disagreement was never settled", "statement": "It was never settled.",
         "kind": "assertion", "grade": "C", "question": st["question"], "aspect": "Who reported it",
         "entities": ["Mandrake::subject"], "rationale": "p.2, last line"},
        {"page": 2, "quote": "no relief from pain", "statement": "No pain relief.", "kind": "assertion", "grade": "D"},
        {"page": 1, "quote": "Later herbalists repeated the claim", "statement": "Repeated untested.",
         "kind": "interpretation", "grade": "C"},
        {"page": 1, "quote": "without testing it", "statement": "Never tested.", "kind": "assertion", "grade": "C"},
    ], defaults={"document": led, "batch": "web-1"}, actor="claude")
    ids = [r["id"] for r in res]
    srv = server.make_server("127.0.0.1", 0, db.db_path(), actor="owner")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    yield base, srv, st, conn, ids
    srv.shutdown()
    srv.server_close()


def flash(headers) -> str:
    return urllib.parse.unquote_plus(headers["Location"])


def test_review_screen_lists_pending_with_context_flags_and_forms(app):
    base, srv, st, conn, ids = app
    page = get(f"{base}/review")
    assert '<span class="navcount" title="pending proposals">4</span>' in page
    assert f"id=p{ids[0]}" in page and "<mark>The disagreement was never settled</mark>" in page
    assert "overlaps claim" in page and "Rationale:</span> p.2, last line" in page
    assert f'action="/proposals/{ids[0]}/accept"' in page and f'action="/proposals/{ids[0]}/reject"' in page
    assert '<form id="bulk" method="post" action="/proposals/bulk"' in page and "form=bulk" in page
    assert "How the extractors are doing" in page and "web-1" in page
    # page viewer: proposals marked apart from claims, and listed beside the page
    viewer = get(f"{base}/doc/{st['docs']['ledger']}?page=2")
    assert f'<mark class="prop" id="p{ids[0]}"' in viewer and "Pending proposals" in viewer
    assert f'<mark id="q{st["claims"]["sleep_only"]}"' in viewer  # the overlapping proposal yields to the claim
    assert f'id="p{ids[1]}"' not in viewer and f"proposal #{ids[1]}" in viewer


def test_accept_with_edits_and_reject_through_gateway(app):
    base, srv, st, conn, ids = app
    status, headers, _ = post(base, f"/proposals/{ids[0]}/accept", {
        "statement": "The ledger leaves it unsettled.", "kind": "assertion", "grade": "D",
        "entities": "Mandrake::subject\r\nLedger:work:object", "question": str(st["question"]),
        "aspect": "Who reported it", "note": "fine", "back": "/review"}, srv.token)
    assert status == 303 and "accepted as claim" in flash(headers) and "edited: entities, grade, statement" in flash(headers)
    cid = conn.execute("SELECT claim_id FROM proposals WHERE id = ?", (ids[0],)).fetchone()[0]
    claim = conn.execute("SELECT * FROM claims WHERE id = ?", (cid,)).fetchone()
    assert claim["created_by"] == "owner" and claim["grade"] == "D"
    assert conn.execute("SELECT 1 FROM question_claims WHERE claim_id = ?", (cid,)).fetchone()
    # accepting unchanged (the form sends the proposal's own values) records no edits
    status, headers, _ = post(base, f"/proposals/{ids[2]}/accept", {
        "statement": "Repeated untested.", "kind": "interpretation", "grade": "C", "entities": "",
        "question": "", "aspect": "", "back": "/review"}, srv.token)
    assert status == 303 and flash(headers).endswith("accepted as claim #%d." % (cid + 1))
    # reject needs a reason
    status, _, body = post(base, f"/proposals/{ids[1]}/reject", {"reason": " "}, srv.token)
    assert status == 400 and "reason is required" in body
    status, headers, _ = post(base, f"/proposals/{ids[1]}/reject", {"reason": "already claim 2"}, srv.token)
    assert status == 303 and "rejected" in flash(headers)
    # decisions are final
    status, _, body = post(base, f"/proposals/{ids[1]}/accept", {"kind": "assertion", "grade": "C"}, srv.token)
    assert status == 400 and "already rejected" in body
    decided = get(f"{base}/review?status=all")
    assert f"claim #{cid}</a>" in decided and "already claim 2" in decided
    claims_page = get(f"{base}/claims")
    assert f"proposal #{ids[0]}</a> by claude, edited entities, grade, statement" in claims_page


def test_bulk_accept_and_reject(app):
    base, srv, st, conn, ids = app
    status, _, body = post(base, "/proposals/bulk", {"ids": [ids[2], ids[3]], "action": "reject", "reason": ""},
                           srv.token)
    assert status == 400 and "reason is required" in body
    status, headers, _ = post(base, "/proposals/bulk", {"ids": [ids[2], ids[3]], "action": "accept"}, srv.token)
    assert status == 303 and f"Accepted 2: #{ids[2]} → claim" in flash(headers)
    status, headers, _ = post(base, "/proposals/bulk", {"ids": [ids[3], ids[1]], "action": "reject",
                                                        "reason": "noise"}, srv.token)
    assert status == 303 and f"Rejected 1: #{ids[1]}." in flash(headers) and "Not done (1)" in flash(headers)
    assert extraction.pending_count(conn) == 1


def test_review_writes_are_guarded(app, monkeypatch):
    base, srv, st, conn, ids = app
    status, _, _ = post(base, f"/proposals/{ids[0]}/accept", {"kind": "assertion", "grade": "C"}, "wrong-token")
    assert status == 403
    status, _, _ = post(base, f"/proposals/{ids[0]}/accept", {"kind": "assertion", "grade": "C"}, srv.token,
                        {"Host": "evil.example"})
    assert status == 403
    srv.read_only = True
    status, _, _ = post(base, f"/proposals/{ids[0]}/reject", {"reason": "x"}, srv.token)
    assert status == 405
    page = get(f"{base}/review")
    assert "/proposals/" not in page.split("How the extractors")[0].replace("/review", "")
    assert extraction.pending_count(conn) == 4


def test_dashboard_actor_cannot_accept_its_own_proposal(conn, src):
    st = fixtures.build_study(conn, src, actor="tester")
    pid, _ = gateway.propose_claim(conn, document_id=st["docs"]["ledger"], page_no=2, actor="owner",
                                   quote="The disagreement was never settled", statement="x", kind="assertion", grade="C")
    srv = server.make_server("127.0.0.1", 0, db.db_path(), actor="owner")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        status, _, body = post(base, f"/proposals/{pid}/accept", {"kind": "assertion", "grade": "C"}, srv.token)
        assert status == 400 and "cannot be accepted by the actor who proposed it" in body
    finally:
        srv.shutdown()
        srv.server_close()
