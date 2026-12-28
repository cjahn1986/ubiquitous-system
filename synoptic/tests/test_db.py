import sqlite3

import pytest

from synoptic import db, gateway


def test_init_is_idempotent(home):
    db.init_db()
    db.init_db()
    c = db.connect()
    assert c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(db.SCHEMA_VERSION)
    assert (home / "library").is_dir()


def test_home_defaults_to_project_data(monkeypatch):
    monkeypatch.delenv("SYNOPTIC_HOME", raising=False)
    assert db.home().name == "data" and db.home().parent.name == "synoptic"


def test_raw_connection_cannot_write(home):
    raw = sqlite3.connect(db.db_path())
    with pytest.raises(sqlite3.OperationalError, match="syn_gateway"):
        raw.execute("INSERT INTO entities(name, type) VALUES ('X', 'other')")
    # ...but it can read.
    assert raw.execute("SELECT count(*) FROM entities").fetchone()[0] == 0
    raw.close()


@pytest.fixture
def populated(conn, pdf_doc):
    """At least one row in every protected table (DELETE triggers fire per row)."""
    a = gateway.add_claim(conn, statement="a", kind="assertion", grade="C", document_id=pdf_doc, page_no=1,
                          quote="given before surgery", entities=[("Mandrake", "organism", "subject")])
    b = gateway.add_claim(conn, statement="b", kind="assertion", grade="D", document_id=pdf_doc, page_no=2,
                          quote="only induced sleep")
    gateway.link_claims(conn, b, a, "contradicts")
    gateway.add_entity(conn, "Dioscorides", "person", aliases=["Pedanius"])
    qid = gateway.add_question(conn, "Was mandrake an anaesthetic?", aspects=["Effect"])
    gateway.include_claim(conn, qid, a, aspect="Effect")
    gateway.propose_claim(conn, document_id=pdf_doc, page_no=2, quote="never settled in the sources",
                          statement="c", kind="assertion", grade="C", actor="claude")
    for t in db.PROTECTED:
        assert conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] > 0, t
    return conn


@pytest.mark.parametrize("table", db.PROTECTED)
def test_delete_refused_on_every_table(populated, table):
    conn = populated
    with pytest.raises(sqlite3.DatabaseError, match="never erases"):
        with conn:
            conn.execute(f"DELETE FROM {table}")


def test_claim_content_is_immutable_but_status_can_change(conn, pdf_doc):
    cid = gateway.add_claim(conn, statement="s", kind="assertion", grade="C", document_id=pdf_doc,
                            page_no=1, quote="given before surgery")
    for col in ("statement", "quote", "grade", "kind", "page_no", "created_by"):
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            with conn:
                conn.execute(f"UPDATE claims SET {col} = 'x' WHERE id = ?", (cid,))
    with conn:
        conn.execute("UPDATE claims SET status_reason = 'ok' WHERE id = ?", (cid,))


def test_audit_log_append_only(conn, pdf_doc):
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        with conn:
            conn.execute("UPDATE audit_log SET actor = 'x'")


def test_check_constraints(conn, pdf_doc):
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute("INSERT INTO claims(statement, kind, grade, document_id, page_no, quote, created_by)"
                         " VALUES ('s', 'rumour', 'A', ?, 1, 'q', 't')", (pdf_doc,))
    with pytest.raises(sqlite3.IntegrityError):  # page 9 does not exist (foreign key)
        with conn:
            conn.execute("INSERT INTO claims(statement, kind, grade, document_id, page_no, quote, created_by)"
                         " VALUES ('s', 'assertion', 'A', ?, 9, 'q', 't')", (pdf_doc,))


def test_readonly_connection(home):
    ro = db.connect(readonly=True)
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("INSERT INTO meta(key, value) VALUES ('a', 'b')")


def test_readonly_requires_database(tmp_path):
    with pytest.raises(FileNotFoundError):
        db.connect(tmp_path / "missing.db", readonly=True)


def test_v1_database_migrates_to_v2_without_data_loss(conn, pdf_doc, home):
    gateway.add_claim(conn, statement="kept", kind="assertion", grade="C", document_id=pdf_doc, page_no=1,
                      quote="given before surgery")
    # Turn this into a Phase 1 (v1) database: drop the Phase 2 tables, set the version back.
    for t in ("question_claims", "question_aspects", "questions"):
        conn.execute(f"DROP TABLE {t}")
    with conn:
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")
    conn.close()
    assert db.ensure_schema() == 1
    c = db.connect()
    assert db.schema_version(c) == db.SCHEMA_VERSION
    assert c.execute("SELECT statement FROM claims").fetchone()[0] == "kept"
    assert c.execute("SELECT count(*) FROM documents").fetchone()[0] == 1
    assert c.execute("SELECT action FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()[0] == "schema.migrate"
    gateway.add_question(c, "works after migration")  # new tables exist and are gated
    with pytest.raises(sqlite3.DatabaseError, match="never erases"):
        with c:
            c.execute("DELETE FROM questions")
    assert db.ensure_schema() is None  # already current
    c.close()


def test_v2_database_migrates_to_current_without_data_loss(conn, src, home):
    from synoptic import fixtures
    st = fixtures.build_study(conn, src, actor="tester")
    before = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ("documents", "pages", "claims", "claim_links", "questions", "question_claims", "audit_log")}
    fixtures.make_v2_database(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(documents)")}
    assert not cols & set(db.DOC_META_COLUMNS) and db.schema_version(conn) == 2
    conn.close()
    assert db.ensure_schema() == 2
    c = db.connect()
    assert db.schema_version(c) == db.SCHEMA_VERSION
    assert set(db.DOC_META_COLUMNS) <= {r[1] for r in c.execute("PRAGMA table_info(documents)")}
    for t, n in before.items():
        assert c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == n + (1 if t == "audit_log" else 0), t
    assert c.execute("SELECT title FROM documents WHERE id = ?", (st["docs"]["ledger"],)).fetchone()[0] \
        == "The Mandrake Ledger"
    # the new columns are gated like the rest, and the citekey index is in place
    gateway.set_document_meta(c, st["docs"]["ledger"], {"citekey": "ledger"})
    with pytest.raises(sqlite3.IntegrityError):
        with c:
            c.execute("UPDATE documents SET citekey = 'ledger' WHERE id = ?", (st["docs"]["herbal"],))
    c.close()


def test_v3_database_migrates_to_v4_and_proposals_are_protected(conn, src, home):
    from synoptic import fixtures
    st = fixtures.build_study(conn, src, actor="tester")
    tables = ("documents", "pages", "claims", "claim_links", "questions", "question_claims")
    before = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
    fixtures.make_v3_database(conn)
    assert db.schema_version(conn) == 3
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'proposals'").fetchone()
    conn.close()
    assert db.ensure_schema() == 3
    c = db.connect()
    assert db.schema_version(c) == db.SCHEMA_VERSION
    for t, n in before.items():
        assert c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == n, t
    pid, _ = gateway.propose_claim(c, document_id=st["docs"]["ledger"], page_no=2, statement="x",
                                   quote="never settled in the sources", kind="assertion", grade="C",
                                   actor="claude")
    raw = sqlite3.connect(db.db_path())
    with pytest.raises(sqlite3.OperationalError, match="syn_gateway"):
        raw.execute("UPDATE proposals SET status = 'accepted' WHERE id = ?", (pid,))
    raw.close()
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        with c:
            c.execute("UPDATE proposals SET statement = 'y' WHERE id = ?", (pid,))
    c.close()
