"""The document library: hashing, storage and page-by-page text extraction (text layer, then OCR).

This module never writes to the database itself: it extracts, then hands the result to
``gateway.add_document``.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from . import db, gateway, ocr

PDF_EXT = {".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
TEXT_EXT = {".txt", ".md", ".markdown", ".text"}

# A PDF page whose text layer has fewer alphanumeric characters than this is OCR'd.
MIN_TEXT_CHARS = 25
OCR_DPI = 300


@dataclass
class Page:
    text: str
    method: str  # 'text' | 'ocr' | 'none'
    confidence: float | None = None


@dataclass
class Extraction:
    kind: str
    pages: list[Page] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def kind_for(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in PDF_EXT:
        return "pdf"
    if ext in IMAGE_EXT:
        return "image"
    if ext in TEXT_EXT:
        return "text"
    raise gateway.GatewayError(
        f"unsupported file type {ext or '(none)'}; supported: "
        + ", ".join(sorted(PDF_EXT | IMAGE_EXT | TEXT_EXT)))


def _alnum_count(text: str) -> int:
    return len(re.findall(r"\w", text))


def _ocr_or_warn(image, label: str, ex: Extraction, use_ocr: bool) -> Page:
    if not use_ocr:
        ex.warnings.append(f"{label}: no text layer and OCR disabled")
        return Page("", "none")
    try:
        r = ocr.ocr_image(image)
    except ocr.OCRUnavailable as e:
        ex.warnings.append(f"{label}: {e}")
        return Page("", "none")
    return Page(r.text, "ocr", r.confidence)


def extract_pdf(path: Path, use_ocr: bool = True) -> Extraction:
    import pypdf
    import pypdfium2 as pdfium

    ex = Extraction("pdf")
    reader = pypdf.PdfReader(str(path))
    rendered = None
    for i, pg in enumerate(reader.pages):
        try:
            text = pg.extract_text() or ""
        except Exception as e:  # damaged page: fall through to OCR
            ex.warnings.append(f"page {i + 1}: text layer unreadable ({e})")
            text = ""
        if _alnum_count(text) >= MIN_TEXT_CHARS:
            ex.pages.append(Page(text.strip(), "text"))
            continue
        if rendered is None:
            rendered = pdfium.PdfDocument(str(path))
        image = rendered[i].render(scale=OCR_DPI / 72).to_pil()
        page = _ocr_or_warn(image, f"page {i + 1}", ex, use_ocr)
        if page.method == "none" and text.strip():
            page = Page(text.strip(), "text")
        ex.pages.append(page)
    if rendered is not None:
        rendered.close()
    return ex


def extract_image(path: Path, use_ocr: bool = True) -> Extraction:
    from PIL import Image, ImageSequence

    ex = Extraction("image")
    with Image.open(path) as im:
        for i, frame in enumerate(ImageSequence.Iterator(im)):
            ex.pages.append(_ocr_or_warn(frame.copy(), f"page {i + 1}", ex, use_ocr))
    return ex


def extract_text(path: Path) -> Extraction:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    chunks = text.split("\f") if "\f" in text else [text]
    return Extraction("text", [Page(c.strip(), "text") for c in chunks])


def extract(path: Path, use_ocr: bool = True) -> Extraction:
    kind = kind_for(path)
    if kind == "pdf":
        return extract_pdf(path, use_ocr)
    if kind == "image":
        return extract_image(path, use_ocr)
    return extract_text(path)


@dataclass
class IngestResult:
    document_id: int
    duplicate: bool
    pages: int
    ocr_pages: int
    warnings: list[str]


def ingest(conn: sqlite3.Connection, path: Path | str, *, title: str | None = None,
           authors: str | None = None, year: int | None = None, notes: str | None = None,
           actor: str | None = None, use_ocr: bool = True) -> IngestResult:
    """Add a file to the library. A file already in the library (same SHA-256) is not re-added."""
    path = Path(path)
    if not path.is_file():
        raise gateway.GatewayError(f"no such file: {path}")
    kind_for(path)  # fail fast on unsupported types
    digest = sha256_file(path)
    existing = conn.execute("SELECT id, pages FROM documents WHERE sha256 = ?", (digest,)).fetchone()
    if existing:
        return IngestResult(existing["id"], True, existing["pages"], 0, [])

    ex = extract(path, use_ocr)
    if not ex.pages:
        raise gateway.GatewayError(f"{path.name}: no pages found")

    dest_dir = db.library_dir() / digest[:2]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{digest}{path.suffix.lower()}"
    if not dest.exists():
        shutil.copy2(path, dest)

    doc_id = gateway.add_document(
        conn, sha256=digest, title=title or path.stem, authors=authors, year=year,
        kind=ex.kind, original_name=path.name,
        stored_path=str(dest.relative_to(db.home())), notes=notes,
        pages=[(p.text, p.method, p.confidence) for p in ex.pages], actor=actor)
    ocr_pages = sum(1 for p in ex.pages if p.method == "ocr")
    return IngestResult(doc_id, False, len(ex.pages), ocr_pages, ex.warnings)


def add_note(conn: sqlite3.Connection, text: str, *, title: str, actor: str | None = None) -> IngestResult:
    """Store a researcher's note as a one-page document, so hypotheses it prompts can be anchored."""
    if not text.strip():
        raise gateway.GatewayError("note is empty")
    digest = hashlib.sha256(("note\0" + title + "\0" + text).encode("utf-8")).hexdigest()
    existing = conn.execute("SELECT id FROM documents WHERE sha256 = ?", (digest,)).fetchone()
    if existing:
        return IngestResult(existing["id"], True, 1, 0, [])
    doc_id = gateway.add_document(
        conn, sha256=digest, title=title, authors=gateway.resolve_actor(actor), year=None,
        kind="note", original_name=None, stored_path=None, notes=None,
        pages=[(text.strip(), "text", None)], actor=actor)
    return IngestResult(doc_id, False, 1, 0, [])


def add_segmented(conn: sqlite3.Connection, segments, *, title: str, authors: str | None = None,
                  year: int | None = None, notes: str | None = None, actor: str | None = None) -> IngestResult:
    """Store a text cited by section (a classical text, an article's paragraphs) as one document whose
    pages are its sections, each carrying its citation label (schema v5). `segments` is a list of
    (label, text). A text already in the library (same SHA-256 of title + labelled sections) is not re-added."""
    segs = [(str(lab or "").strip(), str(txt or "").strip()) for lab, txt in segments]
    if not any(txt for _, txt in segs):                     # empty sections stay, so page numbers keep their places
        raise gateway.GatewayError("no sections with text")
    canonical = json.dumps({"title": title.strip(), "sections": segs}, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(("segmented\0" + canonical).encode("utf-8")).hexdigest()
    existing = conn.execute("SELECT id, pages FROM documents WHERE sha256 = ?", (digest,)).fetchone()
    if existing:
        return IngestResult(existing["id"], True, existing["pages"], 0, [])
    doc_id = gateway.add_document(
        conn, sha256=digest, title=title, authors=authors, year=year, kind="text", original_name=None,
        stored_path=None, notes=notes, pages=[(txt, "text" if txt else "none", None, lab or None) for lab, txt in segs], actor=actor)
    return IngestResult(doc_id, False, len(segs), 0, [])
