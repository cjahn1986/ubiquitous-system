import json

import pytest

from synoptic import gateway, library
from synoptic.gateway import GatewayError, normalize, quote_on_page


# ---------------------------------------------------------------- quote check

@pytest.mark.parametrize("quote,page", [
    ("given before surgery", "root was given\n  before   surgery so that"),
    ("GIVEN BEFORE SURGERY", "given before surgery"),
    ("the “old” remedy", 'the "old" remedy'),
    ("pain-killing root", "pain–killing root"),          # en dash in source
    ("hyphenation works", "hyphen-\nation works"),       # line-break hyphenation
    ("the first effect", "the ﬁrst effect"),              # ligature
    ("it’s known", "it's known"),
])
def test_quote_matches_tolerantly(quote, page):
    assert quote_on_page(quote, page)


@pytest.mark.parametrize("quote,page", [
    ("given after surgery", "given before surgery"),
    ("cured the plague", "mandrake root was given before surgery"),
])
def test_quote_rejects_non_verbatim(quote, page):
    assert not quote_on_page(quote, page)


def test_normalize_collapses_whitespace_and_case():
    assert normalize("  A\tB\n\nC ") == "a b c"


# --------------------------------------------------------------------- claims

def test_add_claim_with_entities_and_audit(conn, pdf_doc):
    cid = gateway.add_claim(conn, statement="Mandrake was an anaesthetic.", kind="assertion", grade="c",
                            document_id=pdf_doc, page_no=1, quote="mandrake root was given before surgery",
                            entities=[("Mandrake", "organism", "subject"), ("Dioscorides", "person", "mentioned")])
    row = conn.execute("SELECT * FROM claims WHERE id = ?", (cid,)).fetchone()
    assert row["grade"] == "C" and row["status"] == "active" and row["created_by"] == "tester"
    names = {r[0] for r in conn.execute("SELECT e.name FROM claim_entities ce JOIN entities e ON e.id=ce.entity_id")}
    assert names == {"Mandrake", "Dioscorides"}
    log = conn.execute("SELECT * FROM audit_log WHERE action = 'claim.add'").fetchone()
    assert json.loads(log["payload"])["quote"] == "mandrake root was given before surgery"


def test_fabricated_quote_rejected_and_nothing_written(conn, pdf_doc):
    before = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    with pytest.raises(GatewayError, match="quote not found"):
        gateway.add_claim(conn, statement="x", kind="assertion", grade="A", document_id=pdf_doc, page_no=1,
                          quote="mandrake cured the plague", entities=[("Plague", "concept", "subject")])
    assert conn.execute("SELECT count(*) FROM claims").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM entities").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == before


def test_quote_must_be_on_the_cited_page(conn, pdf_doc):
    with pytest.raises(GatewayError, match="quote not found"):  # this text is on page 2
        gateway.add_claim(conn, statement="x", kind="assertion", grade="D", document_id=pdf_doc, page_no=1,
                          quote="offered no relief from pain")


@pytest.mark.parametrize("kw,match", [
    (dict(kind="rumour"), "claim kind"),
    (dict(grade="F"), "evidence grade"),
    (dict(statement="  "), "statement is required"),
    (dict(quote="root"), "too short"),
    (dict(page_no=7), "has no page 7"),
    (dict(document_id=99), "no document 99"),
])
def test_claim_validation(conn, pdf_doc, kw, match):
    args = dict(statement="s", kind="assertion", grade="C", document_id=pdf_doc, page_no=1,
                quote="given before surgery")
    args.update(kw)
    with pytest.raises(GatewayError, match=match):
        gateway.add_claim(conn, **args)


def test_unknown_entity_without_type_is_rejected(conn, pdf_doc):
    with pytest.raises(GatewayError, match="give a type"):
        gateway.add_claim(conn, statement="s", kind="assertion", grade="C", document_id=pdf_doc, page_no=1,
                          quote="given before surgery", entities=[("Nobody", None, "subject")])


def _two_claims(conn, doc):
    a = gateway.add_claim(conn, statement="a", kind="assertion", grade="C", document_id=doc, page_no=1,
                          quote="given before surgery")
    b = gateway.add_claim(conn, statement="b", kind="assertion", grade="D", document_id=doc, page_no=2,
                          quote="only induced sleep")
    return a, b


def test_link_claims(conn, pdf_doc):
    a, b = _two_claims(conn, pdf_doc)
    gateway.link_claims(conn, b, a, "contradicts", "sleep vs anaesthesia")
    with pytest.raises(GatewayError, match="already"):
        gateway.link_claims(conn, b, a, "contradicts")
    with pytest.raises(GatewayError, match="itself"):
        gateway.link_claims(conn, a, a, "supports")
    with pytest.raises(GatewayError, match="stance"):
        gateway.link_claims(conn, a, b, "likes")
    with pytest.raises(GatewayError, match="no claim 42"):
        gateway.link_claims(conn, a, 42, "supports")


def test_supersede_and_retract_lifecycle(conn, pdf_doc):
    a, b = _two_claims(conn, pdf_doc)
    with pytest.raises(GatewayError, match="reason"):
        gateway.supersede(conn, a, b, " ")
    gateway.supersede(conn, a, b, "better source")
    row = conn.execute("SELECT * FROM claims WHERE id = ?", (a,)).fetchone()
    assert (row["status"], row["superseded_by"], row["status_reason"]) == ("superseded", b, "better source")
    with pytest.raises(GatewayError, match="already superseded"):
        gateway.retract(conn, a, "again")
    gateway.retract(conn, b, "misread")
    with pytest.raises(GatewayError, match="replacement must be active"):
        c = gateway.add_claim(conn, statement="c", kind="hypothesis", grade="E", document_id=pdf_doc,
                              page_no=1, quote="without testing it")
        gateway.supersede(conn, c, b, "x")
    actions = [r[0] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")]
    assert "claim.supersede" in actions and "claim.retract" in actions


# ------------------------------------------------------------------- entities

def test_entities_aliases_and_lookup(conn):
    eid = gateway.add_entity(conn, "Mandragora officinarum", "organism", aliases=["mandrake", "Mandrake", " "])
    assert gateway.find_entity(conn, "MANDRAKE")["id"] == eid
    with pytest.raises(GatewayError, match="already exists"):
        gateway.add_entity(conn, "mandragora officinarum", "organism")
    gateway.add_entity(conn, "Mandrake", "work")  # same name, different type is allowed
    with pytest.raises(GatewayError, match="ambiguous"):
        gateway.find_entity(conn, "mandrake")
    assert gateway.find_entity(conn, "mandrake", "work")["type"] == "work"
    gateway.add_alias(conn, eid, "Satan's apple")
    assert gateway.find_entity(conn, "satan's apple")["id"] == eid
    with pytest.raises(GatewayError, match="entity type"):
        gateway.add_entity(conn, "X", "planet")


@pytest.mark.parametrize("spec,expected", [
    ("Mandrake", ("Mandrake", None, "mentioned")),
    ("Mandrake:organism", ("Mandrake", "organism", "mentioned")),
    ("Mandrake:organism:subject", ("Mandrake", "organism", "subject")),
    ("Mandrake::object", ("Mandrake", None, "object")),
])
def test_parse_entity_ref(spec, expected):
    assert gateway.parse_entity_ref(spec) == expected


def test_parse_entity_ref_rejects_junk():
    with pytest.raises(GatewayError):
        gateway.parse_entity_ref("a:b:c:d")


def test_hypothesis_anchored_to_note(conn):
    r = library.add_note(conn, "What if mandrake's reputation came from scopolamine content?", title="Idea 1")
    cid = gateway.add_claim(conn, statement="Mandrake's effects may be scopolamine-driven.", kind="hypothesis",
                            grade="E", document_id=r.document_id, page_no=1,
                            quote="reputation came from scopolamine content")
    assert cid
    assert library.add_note(conn, "What if mandrake's reputation came from scopolamine content?",
                            title="Idea 1").duplicate
