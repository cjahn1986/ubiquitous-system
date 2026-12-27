"""Phase 3: bibliographic metadata through the gateway, citation keys, BibTeX and CSL-JSON."""
import json
import sqlite3

import pytest

from synoptic import cite, db, fixtures, gateway, library


@pytest.fixture
def study(conn, src):
    return fixtures.build_study(conn, src, actor="tester")


def last_audit(conn):
    r = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    return r["action"], json.loads(r["payload"])


# ------------------------------------------------------------------ metadata

def test_set_metadata_audits_old_and_new(conn, pdf_doc):
    ch = gateway.set_document_meta(conn, pdf_doc, {"doi": "https://doi.org/10.1234/ABC.1", "year": "1613",
                                                   "csl_type": "manuscript", "container": " Archive "})
    assert ch == {"doi": [None, "10.1234/abc.1"], "year": [1612, 1613], "csl_type": [None, "manuscript"],
                  "container": [None, "Archive"]}
    action, payload = last_audit(conn)
    assert action == "document.meta" and payload == {"changes": ch, "source": "manual"}
    n = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    assert gateway.set_document_meta(conn, pdf_doc, {"year": 1613}) == {}  # no change, no audit row
    assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == n
    gateway.set_document_meta(conn, pdf_doc, {"container": ""})  # empty clears
    assert conn.execute("SELECT container FROM documents WHERE id = ?", (pdf_doc,)).fetchone()[0] is None


@pytest.mark.parametrize("fields, message", [
    ({"doi": "nonsense"}, "not a DOI"), ({"year": "sixteen"}, "whole number"), ({"year": 9999}, "implausible"),
    ({"pmid": "12a"}, "digits only"), ({"url": "ftp://x"}, "http"), ({"csl_type": "blog"}, "CSL type"),
    ({"doi": "10.1000/{x}"}, "percent-encode"), ({"url": "https://x.org/a\\b"}, "percent-encode"),
    ({"citekey": "1abc"}, "must start with a letter"), ({"title": ""}, "keep a title"),
    ({"colour": "red"}, "unknown metadata field"),
])
def test_bad_metadata_is_rejected(conn, pdf_doc, fields, message):
    with pytest.raises(gateway.GatewayError, match=message):
        gateway.set_document_meta(conn, pdf_doc, fields)


def test_duplicate_citekey_and_unknown_source_rejected(conn, src, pdf_doc):
    other = library.add_note(conn, "x" * 20, title="Other").document_id
    gateway.set_document_meta(conn, pdf_doc, {"citekey": "ledger"})
    with pytest.raises(gateway.GatewayError, match="already used by document"):
        gateway.set_document_meta(conn, other, {"citekey": "ledger"})
    with pytest.raises(gateway.GatewayError, match="metadata source"):
        gateway.set_document_meta(conn, other, {"year": 2000}, source="wikipedia")
    with pytest.raises(gateway.GatewayError, match="no document"):
        gateway.set_document_meta(conn, 999, {"year": 2000})


def test_metadata_cannot_be_written_around_the_gateway(home, pdf_doc):
    raw = sqlite3.connect(db.db_path())
    with pytest.raises(sqlite3.DatabaseError):
        with raw:
            raw.execute("UPDATE documents SET doi = '10.1/x' WHERE id = ?", (pdf_doc,))
    raw.close()


# ------------------------------------------------------------------ authors and keys

@pytest.mark.parametrize("text, expected", [
    ("Smith, Jane; Doe, J.", [{"family": "Smith", "given": "Jane"}, {"family": "Doe", "given": "J."}]),
    ("Jane Smith and John Doe", [{"family": "Smith", "given": "Jane"}, {"family": "Doe", "given": "John"}]),
    ("Dioscorides", [{"literal": "Dioscorides"}]),
    ("{World Health Organization}", [{"literal": "World Health Organization"}]),
    ("O'Brien, Ann; {R&D Group}", [{"family": "O'Brien", "given": "Ann"}, {"literal": "R&D Group"}]),
    ("{Smith and Sons} & Jane Doe", [{"literal": "Smith and Sons"}, {"family": "Doe", "given": "Jane"}]),
    ("", []), (None, []),
])
def test_parse_authors(text, expected):
    assert cite.parse_authors(text) == expected


def test_citekeys_are_stable_unique_and_explicit_wins(conn, src):
    pdf = fixtures.make_text_pdf(src / "a.pdf")
    a = library.ingest(conn, pdf, title="The Mandrake Ledger", authors="Anon", year=1612).document_id
    b = library.ingest(conn, fixtures.make_text_pdf(src / "b.pdf", fixtures.HERBAL_PAGES),
                       title="Mandrake in the garden", authors="Anon", year=1612).document_id
    keys = cite.citekeys(conn)
    assert keys[a] == "anon1612mandrakea" and keys[b] == "anon1612mandrakeb"
    assert cite.citekeys(conn) == keys  # stable
    gateway.set_document_meta(conn, b, {"citekey": "garden1612"})
    keys = cite.citekeys(conn)
    assert keys[b] == "garden1612" and keys[a] == "anon1612mandrake"
    # an explicit key equal to another document's generated key pushes the generated one aside
    gateway.set_document_meta(conn, b, {"citekey": "anon1612mandrake"})
    keys = cite.citekeys(conn)
    assert keys[b] == "anon1612mandrake" and keys[a] != keys[b]
    assert len(set(keys.values())) == len(keys)


def test_citekey_is_ascii(conn, src):
    d = library.ingest(conn, fixtures.make_text_pdf(src / "c.pdf"), title="Über die Alraune",
                       authors="Müller, Jörg", year=1900).document_id
    assert cite.citekeys(conn)[d] == "muller1900uber"


# ------------------------------------------------------------------ BibTeX and CSL

def test_bibtex_escapes_and_parses_back(conn, src):
    d = library.ingest(conn, fixtures.make_text_pdf(src / "e.pdf"), title="Costs & 50% of $ #1 under_score {x} ~ ^",
                       authors="O'Brien, Ann; {R&D Group}", year=2001).document_id
    gateway.set_document_meta(conn, d, {"doi": "10.1000/a_b", "csl_type": "article-journal", "container": "J. Herbs"})
    text = cite.bibtex(conn, cite.select_docs(conn))
    entry = text[text.index("@article"):]
    assert r"Costs \& 50\% of \$ \#1 under\_score \{x\} \textasciitilde{} \textasciicircum{}" in entry
    assert r"{R\&D Group}" in entry and "journal   = {J. Herbs}" in entry
    assert "doi       = {10.1000/a_b}" in entry  # DOIs are verbatim, not escaped
    keys = cite.parse_bibtex_keys(text)
    assert [k for _t, k in keys] == [cite.citekeys(conn)[d]]


def test_parse_bibtex_keys_rejects_broken_entries():
    with pytest.raises(ValueError):
        cite.parse_bibtex_keys("@misc{a,\n title = {unbalanced}\n")
    with pytest.raises(ValueError):
        cite.parse_bibtex_keys("@misc{a, title={x}}\n@misc{a, title={y}}\n")  # duplicate key


def test_notes_are_left_out_unless_asked(conn, study):
    docs = cite.select_docs(conn)
    assert study["docs"]["note"] not in {d["id"] for d in docs}
    with_notes = cite.select_docs(conn, include_notes=True)
    assert study["docs"]["note"] in {d["id"] for d in with_notes}
    q_docs = {d["id"] for d in cite.select_docs(conn, question=study["question"])}
    assert q_docs == {study["docs"]["ledger"], study["docs"]["pharmacology"]}  # herbal unused; note left out
    bib = cite.bibtex(conn, with_notes)
    assert len(cite.parse_bibtex_keys(bib)) == 4


def test_csl_json(conn, study):
    gateway.set_document_meta(conn, study["docs"]["pharmacology"],
                              {"authors": "Root, Ada", "doi": "10.5555/x", "csl_type": "book", "publisher": "P"})
    items = json.loads(cite.csl_json(conn, cite.select_docs(conn, include_notes=True)))
    keys = cite.citekeys(conn)
    by_id = {i["id"]: i for i in items}
    pha = by_id[keys[study["docs"]["pharmacology"]]]
    assert pha["type"] == "book" and pha["title"] == "A Modern Pharmacology of Mandrake"
    assert pha["author"] == [{"family": "Root", "given": "Ada"}] and pha["issued"] == {"date-parts": [[1850]]}
    assert pha["DOI"] == "10.5555/x" and pha["publisher"] == "P"
    assert by_id[keys[study["docs"]["note"]]]["type"] == "manuscript"
    assert by_id[keys[study["docs"]["herbal"]]]["type"] == "document" and "issued" not in by_id[keys[study["docs"]["herbal"]]]
    assert all({"id", "type", "title"} <= set(i) for i in items)
