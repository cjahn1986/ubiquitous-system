"""Phase 4 on the command line: extract, propose, review, stats."""
import json
from pathlib import Path

import pytest

from synoptic import cli, fixtures

ROOT = Path(__file__).resolve().parents[2]


def syn(capsys, *argv):
    code = cli.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture
def study(conn, src):
    return fixtures.build_study(conn, src, actor="tester")


def test_extract_import_review_cycle(study, capsys, tmp_path):
    led, q = study["docs"]["ledger"], study["question"]
    sheet = tmp_path / "sheet.md"
    code, _, err = syn(capsys, "extract", led, "--question", q, "--batch", "run1", "-o", sheet)
    assert code == 0 and "wrote the extraction worksheet" in err
    text = sheet.read_text()
    assert "## Page 2 (text layer)" in text and '"batch": "run1"' in text

    batch = {"document": led, "batch": "run1", "question": q, "proposals": [
        {"page": 2, "quote": "The disagreement was never settled in the sources", "aspect": "Who reported it",
         "statement": "The sources never settled it.", "kind": "assertion", "grade": "C",
         "entities": ["Mandrake::subject"], "rationale": "last line of p.2"},
        {"page": 2, "quote": "offered no relief from pain", "statement": "No pain relief.", "kind": "assertion",
         "grade": "D"},
        {"page": 1, "quote": "mandrake cured the plague", "statement": "x", "kind": "assertion", "grade": "C"},
    ]}
    f = tmp_path / "batch.json"
    f.write_text(json.dumps(batch))
    code, out, _ = syn(capsys, "propose", "import", f, "--actor", "claude")
    assert code == 1  # one item refused
    assert "1. stored as proposal 1" in out and "2. stored as proposal 2  [flagged: overlaps claim" in out
    assert "3. refused: quote not found" in out and "3 item(s): 2 stored (1 flagged), 0 duplicate, 1 refused." in out

    code, out, _ = syn(capsys, "proposals")
    assert code == 0 and "#1 [asser C] pending" in out and "flagged: overlaps claim" in out
    code, out, _ = syn(capsys, "propose", "show", 1)
    flat = " ".join(out.split())
    assert out.count("in context:") == 1 and "»The disagreement was never settled in the sources«" in flat
    assert "entities: Mandrake::subject" in out and "rationale: last line of p.2" in out

    code, _, err = syn(capsys, "propose", "accept", 1, "--actor", "claude")
    assert code == 2 and "cannot be accepted by the actor who proposed it" in err
    code, out, _ = syn(capsys, "propose", "accept", 1, "--grade", "b", "--actor", "owner")
    assert code == 0 and "proposal 1 accepted as claim 7 (with edits)" in out
    code, out, _ = syn(capsys, "claim", "show", 7)
    assert "from proposal 1 by claude (batch run1), accepted by owner, edited: grade" in out
    code, out, _ = syn(capsys, "propose", "show", 1)
    assert "edited grade: 'C' → 'B'" in out and "accepted by owner" in out

    code, _, err = syn(capsys, "propose", "reject", 2, "--reason", " ", "--actor", "owner")
    assert code == 2 and "reason is required" in err
    code, out, _ = syn(capsys, "propose", "reject", 2, "--reason", "already claim 2", "--actor", "owner")
    assert code == 0 and "proposal 2 rejected" in out
    code, out, err = syn(capsys, "propose", "accept", 1, 2, "--actor", "owner")
    assert code == 2 and "already accepted" in out and "already rejected" in out

    code, out, _ = syn(capsys, "propose", "stats")
    assert "claude / batch run1" in out and "refused on entry 1" in out
    assert "accepted 1 (0 unchanged, 1 edited), rejected 1" in out and "acceptance rate 50%" in out
    code, out, _ = syn(capsys, "propose", "stats", "--json")
    rows = json.loads(out)
    assert {(r["proposed_by"], r["batch"]) for r in rows} == {("claude", "run1"), ("claude", None)}
    code, out, _ = syn(capsys, "proposals", "--status", "all", "--json")
    assert [p["status"] for p in json.loads(out)] == ["rejected", "accepted"]


def test_propose_add_withdraw_and_stdin_import(study, capsys, monkeypatch):
    import io
    led = study["docs"]["ledger"]
    code, out, _ = syn(capsys, "propose", "add", "--doc", led, "--page", 1, "--quote", "Later herbalists repeated",
                       "--statement", "Herbalists repeated it.", "--kind", "interpretation", "--grade", "c",
                       "--actor", "claude", "--batch", "manual")
    assert code == 0 and "? proposal 1 pending review" in out
    monkeypatch.setattr("sys.stdin", io.StringIO('```json\n[{"document": %d, "page": 1, "quote": '
                                                 '"Later herbalists repeated", "statement": "Herbalists repeated it.",'
                                                 ' "kind": "interpretation", "grade": "C"}]\n```' % led))
    code, out, _ = syn(capsys, "propose", "import", "-", "--actor", "claude")
    assert code == 1 and "duplicate: same as pending proposal 1" in out
    code, _, err = syn(capsys, "propose", "withdraw", 1, "--reason", "x", "--actor", "owner")
    assert code == 2 and "only the proposer" in err
    code, out, _ = syn(capsys, "propose", "withdraw", 1, "--reason", "misread", "--actor", "claude")
    assert code == 0 and "withdrawn" in out
    code, _, err = syn(capsys, "propose", "import", "-", "--actor", "claude")  # stdin now empty
    assert code == 2 and "nothing imported: the batch is empty" in err


def test_extract_errors(study, capsys):
    code, _, err = syn(capsys, "extract", 99)
    assert code == 2 and "no document 99" in err
    code, _, err = syn(capsys, "extract", study["docs"]["ledger"], "--pages", "5")
    assert code == 2 and "no page 5" in err


def test_settings_ask_before_decisions():
    for settings in (ROOT / ".claude" / "settings.json", ROOT / "synoptic" / ".claude" / "settings.json"):
        ask = json.loads(settings.read_text())["permissions"]["ask"]
        assert {"Bash(syn propose accept:*)", "Bash(syn propose reject:*)", "Bash(syn lookup:*)"} <= set(ask)
