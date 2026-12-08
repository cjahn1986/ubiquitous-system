import pytest

from synoptic import fixtures, gateway, library, ocr, queries
from conftest import needs_tesseract


def test_text_pdf_ingest(conn, src, home):
    pdf = fixtures.make_text_pdf(src / "ledger.pdf")
    r = library.ingest(conn, pdf, title="Ledger", authors="Anon.", year=1612)
    assert not r.duplicate and r.pages == 2 and r.ocr_pages == 0
    d = queries.document(conn, r.document_id)
    assert d["kind"] == "pdf" and d["sha256"] == library.sha256_file(pdf)
    assert (home / d["stored_path"]).read_bytes() == pdf.read_bytes()  # original kept, content-addressed
    p1 = queries.page(conn, r.document_id, 1)
    assert p1["method"] == "text" and "Dioscorides" in p1["text"]


def test_duplicate_by_hash_even_if_renamed(conn, src):
    pdf = fixtures.make_text_pdf(src / "a.pdf")
    first = library.ingest(conn, pdf)
    copy = src / "renamed.pdf"
    copy.write_bytes(pdf.read_bytes())
    again = library.ingest(conn, copy)
    assert again.duplicate and again.document_id == first.document_id
    assert conn.execute("SELECT count(*) FROM documents").fetchone()[0] == 1


def test_title_defaults_to_filename(conn, src):
    r = library.ingest(conn, fixtures.make_text_pdf(src / "my-source.pdf"))
    assert queries.document(conn, r.document_id)["title"] == "my-source"


def test_text_file_pages_split_on_form_feed(conn, src):
    f = src / "notes.txt"
    f.write_text("first page text\fsecond page text\f third", encoding="utf-8")
    r = library.ingest(conn, f)
    assert r.pages == 3
    assert queries.page(conn, r.document_id, 2)["text"] == "second page text"


def test_unsupported_and_missing_files(conn, src):
    bad = src / "x.docx"
    bad.write_bytes(b"PK")
    with pytest.raises(gateway.GatewayError, match="unsupported"):
        library.ingest(conn, bad)
    with pytest.raises(gateway.GatewayError, match="no such file"):
        library.ingest(conn, src / "nope.pdf")


@needs_tesseract
def test_image_is_ocrd(conn, src):
    r = library.ingest(conn, fixtures.make_scan_png(src / "scan.png"))
    assert r.ocr_pages == 1
    p = queries.page(conn, r.document_id, 1)
    assert p["method"] == "ocr" and p["ocr_confidence"] > 50
    for w in fixtures.SCAN_EXPECTED_WORDS:
        assert w in p["text"].lower()


@needs_tesseract
def test_scanned_pdf_falls_back_to_ocr(conn, src):
    r = library.ingest(conn, fixtures.make_scanned_pdf(src / "scan.pdf"))
    p = queries.page(conn, r.document_id, 1)
    assert p["method"] == "ocr" and "lighthouse" in p["text"].lower()


@needs_tesseract
def test_claim_on_ocr_text(conn, src):
    r = library.ingest(conn, fixtures.make_scan_png(src / "scan.png"))
    cid = gateway.add_claim(conn, statement="Green lights over the harbour.", kind="assertion", grade="B",
                            document_id=r.document_id, page_no=1, quote="green flashes over the harbour")
    assert cid


def test_no_ocr_flag_leaves_empty_page_with_warning(conn, src):
    r = library.ingest(conn, fixtures.make_scan_png(src / "scan.png"), use_ocr=False)
    assert r.ocr_pages == 0 and r.warnings
    assert queries.page(conn, r.document_id, 1)["method"] == "none"


def test_missing_tesseract_degrades_gracefully(conn, src, monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_cmd", lambda: None)
    r = library.ingest(conn, fixtures.make_scan_png(src / "scan.png"))
    assert any("Tesseract OCR not found" in w for w in r.warnings)
    assert queries.page(conn, r.document_id, 1)["method"] == "none"


def test_search(conn, pdf_doc):
    hits = queries.search(conn, "mandrake surgery")
    assert hits and hits[0]["document_id"] == pdf_doc and hits[0]["page_no"] == 1
    assert queries.search(conn, '"no relief"')[0]["page_no"] == 2
    assert queries.search(conn, 'unbalanced "quote AND (') is not None  # bad FTS syntax falls back
    assert queries.search(conn, "   ") == []
