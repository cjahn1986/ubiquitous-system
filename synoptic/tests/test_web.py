import threading
import urllib.error
import urllib.request

import pytest

from synoptic import db, gateway
from synoptic.web import server


@pytest.fixture
def site(conn, pdf_doc):
    a = gateway.add_claim(conn, statement="Mandrake was used before surgery.", kind="assertion", grade="C",
                          document_id=pdf_doc, page_no=1, quote="mandrake root was given before surgery",
                          entities=[("Mandrake", "organism", "subject"), ("Dioscorides", "person", "mentioned")])
    b = gateway.add_claim(conn, statement="It only induced <sleep>.", kind="interpretation", grade="D",
                          document_id=pdf_doc, page_no=2, quote="only induced sleep",
                          entities=[("Mandrake", None, "subject")])
    gateway.link_claims(conn, b, a, "contradicts")
    srv = server.make_server("127.0.0.1", 0, db.db_path())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", pdf_doc, a, b
    srv.shutdown()
    srv.server_close()


def get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.status, r.read().decode("utf-8")


def test_library_screen(site):
    base, doc, *_ = site
    status, body = get(base + "/library")
    assert status == 200 and "The Mandrake Ledger" in body and "Anon." in body
    status, body = get(base + "/")  # redirect
    assert "Library" in body
    _, body = get(base + "/library?q=surgery")
    assert "<mark>surgery</mark>" in body


def test_document_page_viewer_highlights_quotes(site):
    base, doc, a, _ = site
    _, body = get(f"{base}/doc/{doc}?page=1")
    assert f'<mark id="q{a}"' in body and "extracted via text" in body
    _, body = get(f"{base}/doc/{doc}?page=99")  # clamps to the last page
    assert "Page 2" in body


def test_claims_screen_filters_and_contradictions(site):
    base, doc, a, b = site
    _, body = get(base + "/claims")
    assert "stance-contradicts" in body and "contradicted" in body
    assert "It only induced &lt;sleep&gt;." in body  # escaped
    _, body = get(base + "/claims?kind=interpretation")
    assert f"id='c{b}'" in body and f"id='c{a}'" not in body
    _, body = get(f"{base}/claims?id={a}")
    assert "used before surgery" in body


def test_entities_screens(site):
    base, *_ = site
    _, body = get(base + "/entities")
    assert "Mandrake" in body and "Dioscorides" in body
    _, body = get(base + "/entity/1")
    assert "Appears with" in body and "Assertions (1)" in body and "Interpretations (1)" in body
    assert "Hypothesiss" not in body


def test_audit_and_404(site):
    base, *_ = site
    assert "claim.link" in get(base + "/audit")[1]
    with pytest.raises(urllib.error.HTTPError) as e:
        get(base + "/nope")
    assert e.value.code == 404
    with pytest.raises(urllib.error.HTTPError) as e:
        get(base + "/doc/999")
    assert e.value.code == 404


def test_post_without_token_is_refused(site):
    base, *_ = site
    req = urllib.request.Request(base + "/claims/retract", data=b"a=1&reason=x", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 403


def test_read_only_server_refuses_posts_and_hides_forms(conn, pdf_doc):
    srv = server.make_server("127.0.0.1", 0, db.db_path(), read_only=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        _, body = get(f"{base}/doc/{pdf_doc}?page=1")
        assert "Add claim" not in body and 'method="post"' not in body and "read-only" in body
        req = urllib.request.Request(base + "/claims/retract", data=b"a=1&reason=x&csrf=" + srv.token.encode(),
                                     method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        assert e.value.code == 405
    finally:
        srv.shutdown()
        srv.server_close()


def test_highlight_escapes_and_marks():
    out = server.highlight("a <b> given\nbefore surgery", [(7, "given before surgery")])
    assert out == 'a &lt;b&gt; <mark id="q7" title="claim #7">given\nbefore surgery</mark>'
