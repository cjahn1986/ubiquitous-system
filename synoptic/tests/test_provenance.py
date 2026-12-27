"""Phase 3: the provenance report ("nutrition label") for a question."""
import json

import pytest

from synoptic import cite, fixtures, gateway, provenance


@pytest.fixture
def study(conn, src):
    return fixtures.build_study(conn, src, actor="tester")


def test_report_structure(conn, study):
    rep = provenance.build(conn, study["question"])
    c = study["claims"]
    included = {c[k] for k in ("anaesthetic", "sleep_only", "analgesia", "high_dose", "dose_idea")}
    assert {x["id"] for x in rep["claims"]} == included
    assert rep["profile"]["assertion"]["B"] == 2 and rep["profile"]["hypothesis"]["E"] == 1
    assert rep["links"]["supports"] == 1 and rep["links"]["contradicts"] == 2
    used = {s["document_id"] for s in rep["sources_used"]}
    assert used == {study["docs"]["ledger"], study["docs"]["pharmacology"], study["docs"]["note"]}
    unused = {d["document_id"]: d for d in rep["not_used"]}
    assert set(unused) == {study["docs"]["herbal"]} and unused[study["docs"]["herbal"]]["matches_search_terms"]
    assert rep["gaps"], "the study has known gaps (unused source, no-aspect claim…)"
    actions = {a["action"] for a in rep["audit_trail"]}
    assert {"claim.add", "question.add", "question.included"} <= actions


def test_markdown_lists_every_claim_with_citation_and_quote(conn, study):
    rep = provenance.build(conn, study["question"])
    md = provenance.markdown(rep)
    keys = cite.citekeys(conn)
    for cl in rep["claims"]:
        assert f"**#{cl['id']}**" in md
        assert f"[@{keys[cl['document_id']]}, p. {cl['page']}]" in md
        assert cl["quote"] in md
    for heading in ("## Evidence profile", "## Open gaps", "## Sources used", "## Library documents not used",
                    "## Audit trail"):
        assert heading in md
    assert "Herbal Notes" in md.split("## Library documents not used")[1]


def test_excluded_claims_are_not_counted_but_stay_visible(conn, study):
    gateway.exclude_claim(conn, study["question"], study["claims"]["high_dose"], "off topic", actor="tester")
    rep = provenance.build(conn, study["question"])
    assert study["claims"]["high_dose"] not in {x["id"] for x in rep["claims"]}
    assert any(a["action"] == "question.exclude" for a in rep["audit_trail"])


def test_json_round_trip_and_missing_question(conn, study):
    rep = provenance.build(conn, study["question"])
    assert json.loads(provenance.as_json(rep))["question"]["id"] == study["question"]
    assert provenance.build(conn, 999) is None


def test_empty_question(conn, study):
    q = gateway.add_question(conn, "Nothing gathered yet", actor="tester")
    rep = provenance.build(conn, q)
    assert rep["claims"] == [] and rep["sources_used"] == []
    assert len(rep["not_used"]) == 4  # every document, research notes included, is unused (rule 8)
    assert "No claims" in provenance.markdown(rep) or "0 claim" in provenance.markdown(rep)
