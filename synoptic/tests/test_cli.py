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


# ------------------------------------------------------------------ Phase 3

def test_doc_set_cite_and_show(home, src, capsys, tmp_path):
    from synoptic import cite, db
    st = fixtures.build_study(db.connect(), src, actor="tester")
    led = str(st["docs"]["ledger"])
    code, out, _ = syn(capsys, "doc", "set", led, "--authors", "Anon", "--doi", "https://doi.org/10.1000/A",
                       "--type", "manuscript", "--pages", "1-2", "--citekey", "ledger1612")
    assert code == 0 and "doi (empty) → '10.1000/a'" in out and "citekey (empty) → 'ledger1612'" in out
    code, _, err = syn(capsys, "doc", "set", led, "--doi", "bad")
    assert code == 2 and "not a DOI" in err
    code, _, err = syn(capsys, "doc", "set", str(st["docs"]["herbal"]), "--citekey", "ledger1612")
    assert code == 2 and "already used" in err
    code, _, err = syn(capsys, "doc", "set", led)
    assert code == 2 and "nothing to change" in err
    code, out, _ = syn(capsys, "show", led)
    assert "cite as: @ledger1612" in out and "doi: 10.1000/a" in out and "pp.: 1-2" in out
    code, out, _ = syn(capsys, "cite")
    assert code == 0 and "@unpublished{ledger1612," in out and len(cite.parse_bibtex_keys(out)) == 3
    code, out, _ = syn(capsys, "cite", "--question", str(st["question"]), "--format", "csl-json")
    assert {i["id"] for i in json.loads(out)} == {"ledger1612", "modern1850"}
    target = tmp_path / "refs.bib"
    code, out, err = syn(capsys, "cite", "--doc", str(st["docs"]["note"]), "-o", str(target))
    assert code == 0 and out == "" and "wrote 1 reference" in err and "research note" in target.read_text()
    code, _, err = syn(capsys, "cite", "--doc", "99")
    assert code == 2 and "no document 99" in err


def test_provenance_and_exports(home, src, capsys, tmp_path):
    from synoptic import db
    conn = db.connect()
    st = fixtures.build_study(conn, src, actor="tester")
    fixtures.add_entity_web(conn, src, actor="tester")
    q = str(st["question"])
    code, out, _ = syn(capsys, "provenance", q)
    assert code == 0 and out.startswith("# Provenance:") and "[@mandrake1612, p. 1]" in out
    code, out, _ = syn(capsys, "provenance", q, "--json")
    assert json.loads(out)["question"]["id"] == st["question"]
    code, _, err = syn(capsys, "provenance", "99")
    assert code == 2 and "no question" in err
    code, out, _ = syn(capsys, "export", "graph")
    assert "# E1 = Mandrake (organism)" in out and "9 nodes, 8 edges" in out
    code, out, _ = syn(capsys, "export", "graph", "--question", q, "--of", "sources", "--format", "graphml")
    assert out.startswith("<?xml") and out.count("<node ") == 3
    f = tmp_path / "spec.json"
    code, _, err = syn(capsys, "export", "analogy", "Mandrake", "-o", str(f))
    assert code == 0 and json.loads(f.read_text())["concept"] == "Mandrake"
    code, _, err = syn(capsys, "export", "analogy", "Unicorn")
    assert code == 2 and "no entity" in err


def test_patterns_commands(home, src, capsys, monkeypatch, tmp_path):
    from synoptic import db
    conn = db.connect()
    fixtures.build_study(conn, src, actor="tester")
    fixtures.add_entity_web(conn, src, actor="tester")
    code, out, err = syn(capsys, "patterns", "network")
    if code == 2 and "unavailable" in err:
        pytest.skip(err)
    assert code == 0 and "CAUTION" in out and "VERDICT" in out
    code, out, _ = syn(capsys, "patterns", "analogy", "Mandrake")
    assert code == 0 and "Theodoric" in out and "hypothesis" in out
    monkeypatch.setenv("SYNOPTIC_SCRIPTS", str(tmp_path / "missing"))
    code, _, err = syn(capsys, "patterns", "powerlaw")
    assert code == 2 and "pattern engine unavailable" in err


def test_lookup_command(home, src, capsys, monkeypatch):
    from synoptic import db
    st = fixtures.build_study(db.connect(), src, actor="tester")
    doc = str(st["docs"]["pharmacology"])
    with fixtures.FakeBiblio() as fb:
        for k, v in fb.env().items():
            monkeypatch.setenv(k, v)
        code, out, err = syn(capsys, "lookup", doc, "--doi", fixtures.FAKE_DOI)
        assert code == 0 and "Will send the DOI" in err and "Dry run: nothing written" in out
        assert db.connect().execute("SELECT doi FROM documents WHERE id = ?", (doc,)).fetchone()[0] is None
        code, out, err = syn(capsys, "lookup", doc, "--title", "Mandrake alkaloids")
        assert code == 0 and " 2. " in out and "--pick N" in out
        code, out, _ = syn(capsys, "lookup", doc, "--title", "Mandrake alkaloids", "--pick", "1",
                           "--only", "doi,year", "--apply", "--actor", "owner")
        assert code == 0 and "Applied 2 change(s)" in out and "source=openalex" in out
        c = db.connect()
        assert tuple(c.execute("SELECT doi, year FROM documents WHERE id = ?", (doc,)).fetchone()) == \
            (fixtures.FAKE_DOI, 1999)
        row = c.execute("SELECT actor, payload FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        assert row["actor"] == "owner" and json.loads(row["payload"])["source"] == "openalex"
        code, out, _ = syn(capsys, "lookup", doc, "--pmid", fixtures.FAKE_PMID, "--json")
        assert json.loads(out)["sent"] == {"kind": "pmid", "value": fixtures.FAKE_PMID,
                                           "hosts": [fb.base.split("//")[1]]}
        code, _, err = syn(capsys, "lookup", doc, "--title", "Mandrake alkaloids", "--pick", "7")
        assert code == 2 and "between 1 and 2" in err
        code, _, err = syn(capsys, "lookup", doc, "--doi", "10.5555/none")
        assert code == 2 and "lookup failed" in err
        code, _, err = syn(capsys, "lookup", "99", "--doi", fixtures.FAKE_DOI)
        assert code == 2 and "no document 99" in err
