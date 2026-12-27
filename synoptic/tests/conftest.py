import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from synoptic import db, fixtures, library, ocr  # noqa: E402

needs_tesseract = pytest.mark.skipif(ocr.tesseract_cmd() is None, reason="tesseract not installed")


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    monkeypatch.setenv("SYNOPTIC_HOME", str(h))
    monkeypatch.setenv("SYNOPTIC_ACTOR", "tester")
    db.init_db()
    return h


@pytest.fixture
def conn(home):
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def src(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    return d


@pytest.fixture
def pdf_doc(conn, src):
    """A two-page text-layer PDF in the library; returns its document id."""
    pdf = fixtures.make_text_pdf(src / "ledger.pdf")
    return library.ingest(conn, pdf, title="The Mandrake Ledger", authors="Anon.", year=1612).document_id
