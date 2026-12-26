"""Phase 3: owner-approved metadata lookups, tested against a local stand-in (no internet)."""
import json

import pytest

from synoptic import db, fixtures, gateway, lookup
from synoptic.fixtures import FAKE_DOI, FAKE_PMID, FAKE_TITLE


@pytest.fixture
def fake(monkeypatch):
    with fixtures.FakeBiblio() as fb:
        for k, v in fb.env().items():
            monkeypatch.setenv(k, v)
        monkeypatch.delenv("SYNOPTIC_CONTACT", raising=False)
        yield fb


def test_plan_validates_and_says_what_is_sent(fake):
    p = lookup.plan("doi", "https://doi.org/10.5555/Synoptic.Mandrake")
    assert p.value == FAKE_DOI and p.sources == ["crossref", "openalex"]
    assert FAKE_DOI in p.describe() and "Nothing else from your library is sent" in p.describe()
    assert lookup.plan("doi", FAKE_DOI, "openalex").sources == ["openalex"]
    assert lookup.plan("pmid", " 123 ").value == "123"
    for args, msg in ((("doi", "nope"), "not a DOI"), (("pmid", "12x"), "digits only"),
                      (("pmid", "1", "crossref"), "pubmed"), (("title", "ab"), "few words"),
                      (("title", "long enough", "pubmed"), "openalex"), (("isbn", "1"), "not supported")):
        with pytest.raises(gateway.GatewayError, match=msg):
            lookup.plan(*args)
    assert fake.requests == []  # planning sends nothing


def test_crossref_mapping(fake):
    [c] = lookup.run(lookup.plan("doi", FAKE_DOI))
    assert c.source == "crossref"
    assert c.fields == {"title": FAKE_TITLE, "authors": "Root, Ada; Leaf, Ben; {The Mandrake Consortium}",
                        "year": 1999, "doi": FAKE_DOI, "url": f"https://doi.org/{FAKE_DOI}",
                        "container": "Journal of Imaginary Pharmacology", "publisher": "Imaginary Press",
                        "volume": "12", "issue": "3", "page_range": "45-67", "csl_type": "article-journal"}


def test_doi_falls_back_to_openalex(fake, monkeypatch):
    monkeypatch.setattr(fake, "answer", lambda path, q: (404, {}) if path.startswith("/crossref") else
                        fixtures.FakeBiblio.answer(fake, path, q))
    [c] = lookup.run(lookup.plan("doi", FAKE_DOI))
    assert c.source == "openalex" and c.fields["authors"] == "Root, Ada; Leaf, Ben"
    assert c.fields["pmid"] == FAKE_PMID and c.fields["page_range"] == "45-67"
    assert [r["path"].split("/")[1] for r in fake.requests] == ["crossref", "openalex"]
    with pytest.raises(lookup.LookupFailed, match="crossref: .*openalex: "):
        lookup.run(lookup.plan("doi", "10.5555/missing"))


def test_pubmed_mapping(fake):
    [c] = lookup.run(lookup.plan("pmid", FAKE_PMID))
    assert c.fields["title"] == FAKE_TITLE and c.fields["authors"] == "Root, A; Leaf, B"
    assert c.fields["year"] == 1999 and c.fields["doi"] == FAKE_DOI and c.fields["pmid"] == FAKE_PMID
    q = fake.requests[-1]["query"]
    assert q["id"] == [FAKE_PMID] and q["tool"] == ["synoptic"] and "email" not in q
    with pytest.raises(lookup.LookupFailed, match="no record"):
        lookup.run(lookup.plan("pmid", "1"))


def test_title_search_lists_candidates(fake):
    cands = lookup.run(lookup.plan("title", "Mandrake alkaloids, surgical sleep"))
    assert len(cands) == 2 and cands[1].fields["doi"] == "10.5555/synoptic.reprint"
    assert "(1999)" in cands[0].summary() and "et al." in cands[0].summary()
    sent = fake.requests[-1]["query"]["filter"][0]
    assert sent == "title.search:Mandrake alkaloids surgical sleep"  # commas would split OpenAlex filters
    with pytest.raises(lookup.LookupFailed, match="no work"):
        lookup.run(lookup.plan("title", "nothing like it"))


def test_diff_only_and_fill_only(conn, pdf_doc, fake):
    [c] = lookup.run(lookup.plan("doi", FAKE_DOI))
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (pdf_doc,)).fetchone()
    d = lookup.diff(doc, c.fields)
    assert d["title"] == ["The Mandrake Ledger", FAKE_TITLE] and d["year"] == [1612, 1999]
    assert set(lookup.diff(doc, c.fields, only=["doi", "year"])) == {"doi", "year"}
    filled = lookup.diff(doc, c.fields, fill_only=True)
    assert "title" not in filled and "year" not in filled and "doi" in filled
    with pytest.raises(gateway.GatewayError, match="unknown field"):
        lookup.diff(doc, c.fields, only=["citekey"])  # lookups never set citekeys


def test_dry_run_writes_nothing_and_apply_audits_source(conn, pdf_doc, fake):
    n = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    [c] = lookup.run(lookup.plan("doi", FAKE_DOI))
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (pdf_doc,)).fetchone()
    changes = lookup.diff(doc, c.fields, only=["doi", "container"])
    assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == n  # nothing written yet
    lookup.apply(conn, pdf_doc, changes, c.source, actor="tester")
    row = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    assert row["action"] == "document.meta" and row["actor"] == "tester"
    assert json.loads(row["payload"]) == {"changes": {"doi": [None, FAKE_DOI],
                                                      "container": [None, "Journal of Imaginary Pharmacology"]},
                                          "source": "crossref"}


def test_only_the_identifier_is_sent(conn, pdf_doc, fake, home):
    lookup.run(lookup.plan("doi", FAKE_DOI))
    lookup.run(lookup.plan("pmid", FAKE_PMID))
    sent = fake.everything_sent()
    page_text = " ".join(r[0] for r in conn.execute("SELECT text FROM pages"))
    for secret in ("Dioscorides", "Mandrake Ledger", "surgery", str(home), "tester"):
        assert secret not in sent, secret
    assert all(r.get("method") != "POST" and r["body_length"] == 0 for r in fake.requests)
    assert "Dioscorides" in page_text  # the check above was meaningful
    ua = fake.requests[0]["headers"]["User-Agent"]
    assert ua.startswith("synoptic/") and "mailto" not in ua and "@" not in ua


def test_contact_is_sent_only_when_the_owner_sets_it(fake, monkeypatch):
    monkeypatch.setenv("SYNOPTIC_CONTACT", "owner@example.org")
    lookup.run(lookup.plan("doi", FAKE_DOI))
    assert fake.requests[-1]["headers"]["User-Agent"].endswith("mailto:owner@example.org")


def test_unreachable_service(monkeypatch):
    monkeypatch.setenv("SYNOPTIC_CROSSREF_URL", "http://127.0.0.1:9/crossref")  # discard port: refused
    monkeypatch.setenv("SYNOPTIC_OPENALEX_URL", "http://127.0.0.1:9/openalex")
    with pytest.raises(lookup.LookupFailed, match="could not reach"):
        lookup.run(lookup.plan("doi", FAKE_DOI))


def test_lookup_writes_go_through_the_gateway_only(home, fake):
    import sqlite3
    raw = sqlite3.connect(db.db_path())
    with pytest.raises(sqlite3.DatabaseError):
        with raw:
            raw.execute("UPDATE documents SET doi = 'x'")
    raw.close()
