import sqlite3

import pytest

from synoptic import fixtures, gateway, synopsis
from synoptic.gateway import GatewayError


@pytest.fixture
def study(conn, src):
    return fixtures.build_study(conn, src, actor="tester")


# ------------------------------------------------------------------ gateway

def test_question_with_aspects_and_audit(conn, study):
    q = synopsis.question(conn, study["question"])
    assert q["search_terms"] == "mandrake" and q["created_by"] == "tester"
    assert [a["label"] for a in synopsis.aspects(conn, q["id"])] == ["Effect on pain", "Dose", "Who reported it"]
    actions = {r[0] for r in conn.execute("SELECT action FROM audit_log")}
    assert {"question.add", "question.included"} <= actions


def test_question_validation(conn):
    with pytest.raises(GatewayError, match="title is required"):
        gateway.add_question(conn, "  ")
    with pytest.raises(GatewayError, match="not a valid full-text query"):
        gateway.add_question(conn, "Q", search_terms='"unbalanced')
    qid = gateway.add_question(conn, "Q", aspects=["A", "a", " ", "B"])  # duplicates and blanks dropped
    assert [a["label"] for a in synopsis.aspects(conn, qid)] == ["A", "B"]
    with pytest.raises(GatewayError, match="already has an aspect"):
        gateway.add_aspect(conn, qid, "b")
    with pytest.raises(GatewayError, match="no question 99"):
        gateway.add_aspect(conn, 99, "x")


def test_include_rules(conn, study):
    q, c = study["question"], study["claims"]
    with pytest.raises(GatewayError, match="retracted"):
        gateway.include_claim(conn, q, c["retracted"])
    with pytest.raises(GatewayError, match="has no aspect 'Nope'"):
        gateway.include_claim(conn, q, c["anaesthetic"], aspect="Nope")
    with pytest.raises(GatewayError, match="no claim 999"):
        gateway.include_claim(conn, q, 999)
    assert gateway.include_claim(conn, q, c["anaesthetic"], aspect="Effect on pain") == "unchanged"
    assert gateway.include_claim(conn, q, c["dose_idea"], aspect="Dose") == "moved"


def test_superseded_claim_points_to_replacement(conn, study):
    c = study["claims"]
    gateway.supersede(conn, c["high_dose"], c["analgesia"], "merged")
    q2 = gateway.add_question(conn, "Another question")
    with pytest.raises(GatewayError, match=f"include claim {c['analgesia']} instead"):
        gateway.include_claim(conn, q2, c["high_dose"])


def test_exclude_keeps_the_row_and_can_be_undone(conn, study):
    q, cid = study["question"], study["claims"]["sleep_only"]
    with pytest.raises(GatewayError, match="reason"):
        gateway.exclude_claim(conn, q, cid, "")
    gateway.exclude_claim(conn, q, cid, "off topic")
    row = conn.execute("SELECT * FROM question_claims WHERE question_id=? AND claim_id=?", (q, cid)).fetchone()
    assert row["status"] == "excluded" and row["status_reason"] == "off topic"
    assert cid not in [r["id"] for r in synopsis.members(conn, q)]
    assert cid in [r["id"] for r in synopsis.members(conn, q, include_excluded=True)]
    with pytest.raises(GatewayError, match="already excluded"):
        gateway.exclude_claim(conn, q, cid, "again")
    assert gateway.include_claim(conn, q, cid) == "re-included"
    with pytest.raises(GatewayError, match="not in question"):
        gateway.exclude_claim(conn, q, study["claims"]["retracted"], "x")


def test_question_tables_are_protected(conn, study):
    with pytest.raises(sqlite3.DatabaseError, match="never erases"):
        with conn:
            conn.execute("DELETE FROM question_claims")


# ----------------------------------------------------------------- synopsis

def test_grid_places_claims_by_aspect_and_source(conn, study):
    g = synopsis.grid(conn, study["question"])
    d, c = study["docs"], study["claims"]
    assert [s["id"] for s in g.sources] == [d["ledger"], d["pharmacology"], d["note"]]  # by year, undated last
    labels = [a["label"] for a in g.aspects]
    assert labels == ["Effect on pain", "Dose", "Who reported it", "(unassigned)"]
    aid = {a["label"]: a["id"] for a in g.aspects}
    ids = lambda a, doc: [r["id"] for r in g.cells.get((aid[a], doc), [])]
    assert ids("Effect on pain", d["ledger"]) == [c["anaesthetic"], c["sleep_only"]]
    assert ids("Effect on pain", d["pharmacology"]) == [c["analgesia"]]
    assert ids("Dose", d["pharmacology"]) == [c["high_dose"]]
    assert ids("(unassigned)", d["note"]) == [c["dose_idea"]]
    assert g.stances[c["anaesthetic"]] == {"contradicts", "supports"}


def test_matrix_counts_links_between_sources(conn, study):
    m = synopsis.matrix(conn, study["question"])
    d = study["docs"]
    cell = m.get(d["pharmacology"], d["ledger"])
    assert cell["supports"] == 1 and cell["contradicts"] == 1
    assert len(m.links) == 3  # includes the ledger's internal contradiction
    assert m.get(d["ledger"], d["note"]) == {}


def test_timeline_orders_by_year_undated_last(conn, study):
    t = synopsis.timeline(conn, study["question"])
    assert [y["year"] for y in t] == [1612, 1850, None]
    assert [r["id"] for r in t[0]["sources"][0]["claims"]] == [study["claims"]["anaesthetic"],
                                                                study["claims"]["sleep_only"]]


def test_gap_finder(conn, study):
    gs = synopsis.gaps(conn, study["question"])
    kinds = {(g.kind, g.aspect) for g in gs}
    assert ("empty", "Who reported it") in kinds
    assert ("single_source", "Dose") in kinds
    assert ("single_source", "Effect on pain") not in kinds
    assert ("uncompared", "Effect on pain") not in kinds  # sources are linked
    unused = [g for g in gs if g.kind == "unused_source"]
    assert [g.refs["document_id"] for g in unused] == [study["docs"]["herbal"]]
    assert sum(1 for g in gs if g.kind == "contradiction") == 2
    assert any(g.kind == "unassigned" for g in gs)


def test_gaps_weak_no_assertion_and_uncompared(conn, src):
    st = fixtures.build_study(conn, src)
    q = gateway.add_question(conn, "Weak question", aspects=["Speculation", "Two sources"])
    c = st["claims"]
    gateway.include_claim(conn, q, c["dose_idea"], aspect="Speculation")
    gateway.include_claim(conn, q, c["anaesthetic"], aspect="Two sources")
    gateway.include_claim(conn, q, c["high_dose"], aspect="Two sources")
    kinds = {(g.kind, g.aspect) for g in synopsis.gaps(conn, q)}
    assert ("weak", "Speculation") in kinds and ("no_assertion", "Speculation") in kinds
    assert ("uncompared", "Two sources") in kinds


def test_candidates(conn, study):
    q = gateway.add_question(conn, "Empty, no terms")
    assert {c["id"] for c in synopsis.candidates(conn, q)}  # falls back to recent claims
    cands = synopsis.candidates(conn, study["question"])
    assert all(c["id"] not in study["claims"].values() or c["id"] == study["claims"]["retracted"] for c in cands)
    assert study["claims"]["retracted"] not in {c["id"] for c in cands}  # only active claims


def test_questions_list_counts(conn, study):
    row = next(r for r in synopsis.questions(conn) if r["id"] == study["question"])
    assert (row["aspect_count"], row["claim_count"], row["source_count"]) == (3, 5, 3)
