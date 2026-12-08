import json

import pytest

from synoptic import cli, fixtures


def syn(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_full_cli_workflow(home, src, capsys):
    pdf = fixtures.make_text_pdf(src / "ledger.pdf")
    code, out, _ = syn(capsys, "add", str(pdf), "--title", "Ledger", "--year", "1612")
    assert code == 0 and "document 1, 2 page(s)" in out
    code, out, _ = syn(capsys, "add", str(pdf))
    assert code == 0 and "already in the library" in out

    code, out, _ = syn(capsys, "docs")
    assert "Ledger" in out
    code, out, _ = syn(capsys, "show", "1", "--page", "2")
    assert "only induced sleep" in out
    code, out, _ = syn(capsys, "search", "relief")
    assert "doc 1 p.2" in out

    code, out, _ = syn(capsys, "claim", "add", "--doc", "1", "--page", "1",
                       "--quote", "mandrake root was given before surgery",
                       "--statement", "Mandrake was used before surgery.", "--kind", "assertion", "--grade", "c",
                       "--entity", "Mandrake:organism:subject", "--entity", "Dioscorides:person", "--actor", "claude")
    assert code == 0 and "claim 1" in out
    code, out, _ = syn(capsys, "claim", "add", "--doc", "1", "--page", "2", "--quote", "only induced sleep",
                       "--statement", "Mandrake only induced sleep.", "--kind", "assertion", "--grade", "D",
                       "--entity", "mandrake")
    assert code == 0
    code, out, err = syn(capsys, "claim", "add", "--doc", "1", "--page", "1", "--quote", "cured the plague",
                         "--statement", "x", "--kind", "assertion", "--grade", "A")
    assert code == 2 and "quote not found" in err

    assert syn(capsys, "claim", "link", "2", "1", "--stance", "contradicts")[0] == 0
    code, out, _ = syn(capsys, "claim", "show", "1")
    assert "contradicted by claim 2" in out and "Mandrake (organism, subject)" in out
    code, out, _ = syn(capsys, "claims", "--entity", "Mandrake")
    assert "#1" in out and "#2" in out and "⚡" in out

    assert syn(capsys, "claim", "retract", "2", "--reason", "misread")[0] == 0
    code, out, _ = syn(capsys, "claims", "--status", "retracted", "--json")
    assert [c["id"] for c in json.loads(out)] == [2]

    assert syn(capsys, "entity", "add", "Pliny the Elder", "--type", "person", "--alias", "Pliny")[0] == 0
    code, out, _ = syn(capsys, "entities")
    assert "Pliny the Elder" in out and "aka Pliny" in out
    code, out, _ = syn(capsys, "entity", "show", "1")
    assert "appears with: Dioscorides" in out

    code, out, _ = syn(capsys, "log", "--json")
    log = json.loads(out)
    assert {e["action"] for e in log} >= {"document.add", "claim.add", "claim.link", "claim.retract", "entity.add"}
    assert any(e["actor"] == "claude" for e in log)


def test_note_command(home, capsys):
    code, out, _ = syn(capsys, "note", "Perhaps the two accounts describe different doses.", "--title", "Dose idea")
    assert code == 0 and "document 1" in out


def test_commands_need_init(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SYNOPTIC_HOME", str(tmp_path / "empty"))
    code, _, err = syn(capsys, "docs")
    assert code == 2 and "syn init" in err
    code, out, _ = syn(capsys, "init")
    assert code == 0 and "ready" in out


def test_argument_validation(home, capsys):
    with pytest.raises(SystemExit):
        cli.main(["claim", "add", "--doc", "1", "--page", "1", "--quote", "q", "--statement", "s",
                  "--kind", "rumour", "--grade", "A"])


def test_question_commands(home, src, capsys):
    from synoptic import db, fixtures
    conn = db.connect()
    st = fixtures.build_study(conn, src)
    conn.close()
    c = st["claims"]
    code, out, _ = syn(capsys, "question", "add", "Did mandrake travel?", "--terms", "traded", "--aspect", "Trade")
    assert code == 0 and "question 2" in out
    code, out, _ = syn(capsys, "question", "include", "2", str(c["anaesthetic"]), str(c["analgesia"]),
                       "--aspect", "Trade")
    assert code == 0 and out.count("included under 'Trade'") == 2
    code, _, err = syn(capsys, "question", "include", "2", str(c["retracted"]))
    assert code == 2 and "retracted" in err
    assert syn(capsys, "question", "aspect", "2", "Routes")[0] == 0
    assert syn(capsys, "question", "exclude", "2", str(c["analgesia"]), "--reason", "off topic")[0] == 0
    code, out, _ = syn(capsys, "questions")
    assert "Did mandrake travel?" in out and "Was mandrake used" in out
    code, out, _ = syn(capsys, "question", "show", "1")
    assert "SYNOPSIS" in out and "▸ Effect on pain" in out and "AGREEMENT" in out and "TIMELINE" in out
    assert "1 supports, 1 contradicts" in out
    code, out, _ = syn(capsys, "question", "show", "1", "--json")
    data = json.loads(out)
    assert [y["year"] for y in data["timeline"]] == [1612, 1850, None]
    code, out, _ = syn(capsys, "question", "gaps", "1")
    assert "Single source" in out and "Herbal Notes matches" in out
    code, out, _ = syn(capsys, "question", "gaps", "1", "--json")
    assert {g["kind"] for g in json.loads(out)} >= {"empty", "single_source", "unused_source", "contradiction"}
    code, _, err = syn(capsys, "question", "show", "99")
    assert code == 2 and "no question 99" in err
