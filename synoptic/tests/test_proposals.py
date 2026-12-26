"""Phase 4 gateway: proposals are checked on entry, pending until someone else decides, final once decided."""
import json
import sqlite3

import pytest

from synoptic import fixtures, gateway, queries
from synoptic.gateway import GatewayError


@pytest.fixture
def study(conn, src):
    return fixtures.build_study(conn, src, actor="tester")


def propose(conn, study, **kw):
    args = dict(document_id=study["docs"]["ledger"], page_no=2, quote="The disagreement was never settled",
                statement="The sources never settled the disagreement.", kind="assertion", grade="C",
                actor="claude")
    args.update(kw)
    return gateway.propose_claim(conn, **args)


def audit(conn, action):
    return [dict(r) for r in conn.execute("SELECT * FROM audit_log WHERE action = ? ORDER BY id", (action,))]


def test_valid_proposal_is_pending_and_not_a_claim(conn, study):
    claims_before = conn.execute("SELECT count(*) FROM claims").fetchone()[0]
    pid, flags = propose(conn, study, entities=["Mandrake::subject", "Disagreement:concept:object"],
                         question_id=study["question"], aspect="Who reported it", rationale="p.2 says so",
                         batch="b1")
    row = conn.execute("SELECT * FROM proposals WHERE id = ?", (pid,)).fetchone()
    assert row["status"] == "pending" and row["proposed_by"] == "claude" and row["batch"] == "b1"
    assert json.loads(row["entities"]) == [{"name": "Mandrake", "type": None, "role": "subject"},
                                           {"name": "Disagreement", "type": "concept", "role": "object"}]
    assert flags == {}
    assert conn.execute("SELECT count(*) FROM claims").fetchone()[0] == claims_before
    # proposing creates no entity: that waits for acceptance
    assert gateway.find_entity(conn, "Disagreement") is None
    assert audit(conn, "proposal.add")[-1]["target_id"] == pid


@pytest.mark.parametrize("kw, reason", [
    ({"quote": "the root cured the plague entirely"}, "quote not found"),
    ({"quote": "never"}, "too short"),
    ({"page_no": 9}, "has no page 9"),
    ({"document_id": 999}, "no document 999"),
    ({"kind": "fact"}, "kind must be one of"),
    ({"grade": "Z"}, "evidence grade"),
    ({"statement": "  "}, "statement is required"),
    ({"entities": ["Nobody"]}, "unknown entity 'Nobody'"),
    ({"entities": ["Mandrake:plant"]}, "entity type must be one of"),
    ({"question_id": 99}, "no question 99"),
    ({"aspect": "Dose"}, "an aspect needs a question"),
    ({"question_id": 1, "aspect": "Colour"}, "has no aspect 'Colour'"),
    ({"page_no": "two"}, "page must be a number"),
])
def test_bad_proposals_are_refused_and_audited(conn, study, kw, reason):
    n = conn.execute("SELECT count(*) FROM proposals").fetchone()[0]
    with pytest.raises(GatewayError, match=reason):
        propose(conn, study, batch="bad", **kw)
    assert conn.execute("SELECT count(*) FROM proposals").fetchone()[0] == n
    refused = audit(conn, "proposal.refused")[-1]
    payload = json.loads(refused["payload"])
    assert refused["actor"] == "claude" and payload["batch"] == "bad" and reason.split("'")[0] in payload["reason"]


def test_duplicate_of_pending_is_refused_overlap_and_rejected_quote_are_flagged(conn, study):
    pid, _ = propose(conn, study)
    with pytest.raises(gateway.Duplicate) as e:
        propose(conn, study, statement="the sources never settled the disagreement. ")
    assert e.value.existing == pid
    assert json.loads(audit(conn, "proposal.refused")[-1]["payload"])["duplicate_of"] == pid
    # overlapping an existing active claim ("offered no relief from pain at all", ledger p.2)
    p2, flags = propose(conn, study, quote="no relief from pain", statement="No pain relief.")
    assert flags == {"overlaps_claim": [study["claims"]["sleep_only"]]}
    gateway.reject_proposal(conn, p2, "already a claim", actor="owner")
    _, flags = propose(conn, study, quote="no relief from pain", statement="Pain was not relieved.")
    assert flags["previously_rejected"] == [p2]


def test_accept_creates_claim_in_one_transaction_and_records_edits(conn, study):
    pid, _ = propose(conn, study, entities=["Mandrake::subject"], question_id=study["question"],
                     aspect="Who reported it", batch="b1")
    cid = gateway.accept_proposal(conn, pid, actor="owner", note="good",
                                  edits={"grade": "d", "statement": "The ledger leaves it unsettled.",
                                         "entities": ["Mandrake::subject", "Ledger:work:object"]})
    claim = conn.execute("SELECT * FROM claims WHERE id = ?", (cid,)).fetchone()
    assert claim["created_by"] == "owner" and claim["grade"] == "D" and claim["statement"] == "The ledger leaves it unsettled."
    p = conn.execute("SELECT * FROM proposals WHERE id = ?", (pid,)).fetchone()
    assert (p["status"], p["claim_id"], p["decided_by"], p["proposed_by"]) == ("accepted", cid, "owner", "claude")
    edits = json.loads(audit(conn, "proposal.accept")[-1]["payload"])["edits"]
    assert edits["grade"] == ["C", "D"] and edits["statement"][0].startswith("The sources never")
    assert [r for r in edits["entities"][1] if r["name"] == "Ledger"] and set(edits) == {"grade", "statement", "entities"}
    qc = conn.execute("SELECT qa.label FROM question_claims q JOIN question_aspects qa ON qa.id = q.aspect_id"
                      " WHERE q.claim_id = ?", (cid,)).fetchone()
    assert qc["label"] == "Who reported it"
    assert json.loads(audit(conn, "claim.add")[-1]["payload"])["from_proposal"] == pid
    assert gateway.find_entity(conn, "Ledger", "work") is not None


def test_proposer_cannot_accept_or_reject_and_reviewer_cannot_withdraw(conn, study):
    pid, _ = propose(conn, study)
    with pytest.raises(GatewayError, match="cannot be accepted by the actor who proposed it"):
        gateway.accept_proposal(conn, pid, actor="Claude")
    with pytest.raises(GatewayError, match="withdraw it instead"):
        gateway.reject_proposal(conn, pid, "meh", actor="claude")
    with pytest.raises(GatewayError, match="only the proposer"):
        gateway.withdraw_proposal(conn, pid, "meh", actor="owner")
    gateway.withdraw_proposal(conn, pid, "misread the page", actor="claude")
    assert conn.execute("SELECT status FROM proposals WHERE id = ?", (pid,)).fetchone()[0] == "withdrawn"


def test_accept_rechecks_the_quote_and_failure_changes_nothing(conn, study):
    pid, _ = propose(conn, study, question_id=study["question"], aspect="Dose")
    counts = lambda: [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: E731
                      for t in ("claims", "question_claims", "audit_log")]
    before = counts()
    with pytest.raises(GatewayError, match="quote not found"):
        gateway.accept_proposal(conn, pid, actor="owner", edits={"quote": "an invented sentence here"})
    with pytest.raises(GatewayError, match="cannot edit"):
        gateway.accept_proposal(conn, pid, actor="owner", edits={"document_id": 2})
    assert counts() == before
    assert conn.execute("SELECT status FROM proposals WHERE id = ?", (pid,)).fetchone()[0] == "pending"
    # clearing the target question, and accepting with no entities
    cid = gateway.accept_proposal(conn, pid, actor="owner", edits={"question_id": "", "entities": []})
    assert not conn.execute("SELECT 1 FROM question_claims WHERE claim_id = ?", (cid,)).fetchone()


def test_reject_needs_reason_and_decisions_are_final(conn, study):
    pid, _ = propose(conn, study)
    with pytest.raises(GatewayError, match="reason is required"):
        gateway.reject_proposal(conn, pid, " ", actor="owner")
    gateway.reject_proposal(conn, pid, "not what the page says", actor="owner")
    p = conn.execute("SELECT * FROM proposals WHERE id = ?", (pid,)).fetchone()
    assert p["status"] == "rejected" and p["decision_note"] == "not what the page says"
    for call in (lambda: gateway.accept_proposal(conn, pid, actor="owner"),
                 lambda: gateway.reject_proposal(conn, pid, "again", actor="owner")):
        with pytest.raises(GatewayError, match="already rejected"):
            call()
    with pytest.raises(sqlite3.DatabaseError, match="stays decided"):
        with conn:
            conn.execute("UPDATE proposals SET status = 'pending' WHERE id = ?", (pid,))
    with pytest.raises(sqlite3.DatabaseError, match="never erases"):
        with conn:
            conn.execute("DELETE FROM proposals")


def test_propose_many_reports_each_item(conn, study):
    led = study["docs"]["ledger"]
    items = [
        {"page": 2, "quote": "The disagreement was never settled", "statement": "Unsettled.", "kind": "assertion",
         "grade": "C"},
        {"page": 2, "quote": "The disagreement was never settled", "statement": "Unsettled.", "kind": "assertion",
         "grade": "C"},
        {"page": 2, "quote": "no relief from pain", "statement": "No relief.", "kind": "assertion", "grade": "D"},
        {"page": 1, "quote": "a sentence that is not there", "statement": "x", "kind": "assertion", "grade": "C"},
        {"page": 1, "qoute": "typo", "statement": "x", "kind": "assertion", "grade": "C"},
        {"page": 1, "statement": "x", "kind": "assertion", "grade": "C"},
        "not an object",
    ]
    res = gateway.propose_many(conn, items, defaults={"document": led, "batch": "run-1"}, actor="claude")
    assert [r["status"] for r in res] == ["stored", "duplicate", "stored", "refused", "refused", "refused", "refused"]
    assert res[2]["flags"] == {"overlaps_claim": [study["claims"]["sleep_only"]]}
    assert "unknown field(s): qoute" in res[4]["reason"] and res[5]["reason"] == "missing quote"
    assert len(audit(conn, "proposal.refused")) == 5
    assert {r["batch"] for r in conn.execute("SELECT batch FROM proposals")} == {"run-1"}


def test_pending_proposals_stay_out_of_claims_and_questions(conn, study):
    propose(conn, study, question_id=study["question"], aspect="Dose")
    assert all(c["statement"] != "The sources never settled the disagreement."
               for c in queries.claims(conn))


def test_provenance_marks_claims_from_proposals(conn, study):
    from synoptic import provenance
    pid, _ = propose(conn, study, question_id=study["question"], aspect="Who reported it", batch="b1")
    cid = gateway.accept_proposal(conn, pid, actor="owner", edits={"grade": "D"})
    rep = provenance.build(conn, study["question"])
    assert rep["assisted"] == {"claims": 1, "of": 6, "proposers": ["claude"], "edited": 1}
    [c] = [c for c in rep["claims"] if c["id"] == cid]
    assert c["origin"] == {"proposal_id": pid, "proposed_by": "claude", "batch": "b1", "accepted_by": "owner",
                           "edited": ["grade"]}
    assert all(c["origin"] is None for c in rep["claims"] if c["id"] != cid)
    assert {r["action"] for r in rep["audit_trail"]} >= {"proposal.add", "proposal.accept"}
    md = provenance.markdown(rep)
    assert "1 of 6 claims came from assisted extraction (proposed by claude" in md
    assert f"proposed by claude (batch b1) as proposal #{pid}, accepted by owner, edited: grade" in md
