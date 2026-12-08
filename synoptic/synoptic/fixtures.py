"""Generate sample documents for tests and `syn check` (no files shipped, nothing downloaded)."""
from __future__ import annotations

from pathlib import Path

TEXT_PDF_PAGES = [
    ["The Mandrake Ledger, page one.",
     "Dioscorides records that mandrake root was given before surgery",
     "so that patients would not feel the cut.",
     "Later herbalists repeated the claim without testing it."],
    ["Page two of the ledger.",
     "A rival account insists the root only induced sleep and",
     "offered no relief from pain at all.",
     "The disagreement was never settled in the sources."],
]

SCAN_LINES = [
    "EYEWITNESS REPORT",
    "The lighthouse keeper saw",
    "green flashes over the harbour",
    "on three consecutive nights.",
]
SCAN_EXPECTED_WORDS = ["eyewitness", "lighthouse", "keeper", "green", "flashes", "harbour", "consecutive"]


def _pdf_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_text_pdf(path: Path, pages: list[list[str]] = TEXT_PDF_PAGES) -> Path:
    """Write a minimal, valid PDF with a real text layer (Helvetica), one list of lines per page."""
    objs: list[bytes] = []
    n_pages = len(pages)
    font_id = 3 + 2 * n_pages
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n_pages))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    for i, lines in enumerate(pages):
        content_id = 4 + 2 * i
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode())
        ops = ["BT", "/F1 12 Tf", "16 TL", "72 720 Td"]
        for line in lines:
            ops.append(f"({_pdf_escape(line)}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path = Path(path)
    path.write_bytes(bytes(out))
    return path


def _scan_image(lines: list[str] = SCAN_LINES):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    font = ImageFont.load_default(size=56)
    img = Image.new("L", (1700, 160 + 90 * len(lines)), color=250)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((90, 80 + 90 * i), line, fill=20, font=font)
    return img.rotate(0.6, fillcolor=250, expand=False).filter(ImageFilter.GaussianBlur(0.6))


def make_scan_png(path: Path, lines: list[str] = SCAN_LINES) -> Path:
    """A 'scanned' page: text rendered to pixels only (slightly skewed and blurred), no text layer."""
    path = Path(path)
    _scan_image(lines).save(path)
    return path


def make_scanned_pdf(path: Path, lines: list[str] = SCAN_LINES) -> Path:
    """A PDF whose only page is an image (no text layer), so ingest must fall back to OCR."""
    path = Path(path)
    _scan_image(lines).convert("RGB").save(path, "PDF", resolution=200)
    return path


# ------------------------------------------------------------------ Phase 2 study

PHARMACOLOGY_PAGES = [
    ["A Modern Pharmacology of Mandrake.",
     "Mandrake root contains scopolamine and hyoscyamine.",
     "These alkaloids cause deep sedation and some analgesia",
     "but only at high doses close to the toxic range."],
]
HERBAL_PAGES = [
    ["Herbal Notes, undated manuscript.",
     "Mandrake was gathered at night and traded at high prices.",
     "Nothing is said here of its use in surgery."],
]


def build_study(conn, src: Path, actor: str = "check") -> dict:
    """A three-source study on one question, used by tests and `syn check` (BRIEF.md section 11).

    Sources: the Mandrake Ledger (1612), a modern pharmacology (1850), an undated herbal that
    matches the search terms but contributes no claims, and an undated research note.
    """
    from . import gateway, library

    src = Path(src)
    led = library.ingest(conn, make_text_pdf(src / "ledger.pdf"), title="The Mandrake Ledger", year=1612,
                         actor=actor).document_id
    pha = library.ingest(conn, make_text_pdf(src / "pharmacology.pdf", PHARMACOLOGY_PAGES),
                         title="A Modern Pharmacology of Mandrake", year=1850, actor=actor).document_id
    herb = library.ingest(conn, make_text_pdf(src / "herbal.pdf", HERBAL_PAGES), title="Herbal Notes",
                          actor=actor).document_id
    note = library.add_note(conn, "Perhaps both accounts are right at different doses.", title="Dose idea",
                            actor=actor).document_id

    def claim(doc, page, quote, statement, kind="assertion", grade="C", ents=(("Mandrake", "organism", "subject"),)):
        return gateway.add_claim(conn, statement=statement, kind=kind, grade=grade, document_id=doc, page_no=page,
                                 quote=quote, entities=list(ents), actor=actor)

    c = {
        "anaesthetic": claim(led, 1, "mandrake root was given before surgery",
                             "Mandrake root was used as a surgical anaesthetic.", grade="C"),
        "sleep_only": claim(led, 2, "offered no relief from pain at all",
                            "Mandrake induced sleep but gave no pain relief.", grade="D"),
        "analgesia": claim(pha, 1, "deep sedation and some analgesia",
                           "Mandrake alkaloids give sedation and some pain relief.", grade="B"),
        "high_dose": claim(pha, 1, "only at high doses close to the toxic range",
                           "The effect needs doses close to toxic.", grade="B"),
        "dose_idea": claim(note, 1, "both accounts are right at different doses",
                           "The two old accounts may describe different doses.", kind="hypothesis", grade="E"),
        "retracted": claim(pha, 1, "Mandrake root contains scopolamine",
                           "Mandrake contains scopolamine (duplicate wording).", grade="B"),
    }
    gateway.retract(conn, c["retracted"], "duplicate of a better-worded claim", actor=actor)
    gateway.link_claims(conn, c["sleep_only"], c["anaesthetic"], "contradicts", actor=actor)
    gateway.link_claims(conn, c["analgesia"], c["anaesthetic"], "supports", actor=actor)
    gateway.link_claims(conn, c["analgesia"], c["sleep_only"], "contradicts", actor=actor)

    q = gateway.add_question(conn, "Was mandrake used as a surgical anaesthetic?",
                             description="What the sources say about mandrake and pain.",
                             search_terms="mandrake", aspects=["Effect on pain", "Dose", "Who reported it"],
                             actor=actor)
    gateway.include_claim(conn, q, c["anaesthetic"], aspect="Effect on pain", actor=actor)
    gateway.include_claim(conn, q, c["sleep_only"], aspect="Effect on pain", actor=actor)
    gateway.include_claim(conn, q, c["analgesia"], aspect="Effect on pain", actor=actor)
    gateway.include_claim(conn, q, c["high_dose"], aspect="Dose", note="the key qualifier", actor=actor)
    gateway.include_claim(conn, q, c["dose_idea"], actor=actor)  # no aspect
    return {"question": q, "docs": {"ledger": led, "pharmacology": pha, "herbal": herb, "note": note},
            "claims": c}
