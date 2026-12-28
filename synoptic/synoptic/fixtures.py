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


WEB_LINES = [
    "Night Garden Notes.",
    "Mandrake and belladonna were both called sleep herbs.",
    "Henbane was mixed with mandrake in the sleeping sponge.",
    "Theodoric described the sleeping sponge in his surgery.",
    "Willow bark was chewed to ease a fever.",
    "A lighthouse keeper kept a garden of poppies.",
]
# The whole-library entity graph after build_study + add_entity_web (active claims only):
WEB_EXPECTED = {"nodes": 9, "edges": 8, "isolated": ["Poppy"],
                "mandrake_neighbours": {"Belladonna", "Sleep", "Henbane", "Sleeping sponge"},
                "analogy_candidates": {"Theodoric", "Willow", "Fever", "Poppy"}}


def add_entity_web(conn, src: Path, actor: str = "check") -> dict:
    """A text document whose claims tie several entities together (Phase 3 graph tests).

    Not included in build_study's question, so the Phase 2 synopsis is unchanged.
    """
    from . import gateway, library

    path = Path(src) / "night-garden.txt"
    path.write_text("\n".join(WEB_LINES) + "\n", encoding="utf-8")
    doc = library.ingest(conn, path, title="Night Garden Notes", year=1590, actor=actor).document_id
    spec = [
        ("Mandrake and belladonna were both called sleep herbs", "Mandrake and belladonna were sleep herbs.",
         [("Mandrake", None, "subject"), ("Belladonna", "organism", "subject"), ("Sleep", "concept", "object")]),
        ("Henbane was mixed with mandrake in the sleeping sponge", "Henbane and mandrake went into the sleeping sponge.",
         [("Henbane", "organism", "subject"), ("Mandrake", None, "subject"), ("Sleeping sponge", "substance", "object")]),
        ("Theodoric described the sleeping sponge", "Theodoric described the sleeping sponge.",
         [("Theodoric", "person", "subject"), ("Sleeping sponge", None, "object")]),
        ("Willow bark was chewed to ease a fever", "Willow bark was chewed against fever.",
         [("Willow", "organism", "subject"), ("Fever", "concept", "object")]),
        ("kept a garden of poppies", "A lighthouse keeper grew poppies.", [("Poppy", "organism", "subject")]),
    ]
    claims = [gateway.add_claim(conn, statement=st, kind="assertion", grade="C", document_id=doc, page_no=1,
                                quote=q, entities=ents, actor=actor) for q, st, ents in spec]
    return {"document": doc, "claims": claims}


# ------------------------------------------------- Phase 3: stand-in metadata services

FAKE_DOI = "10.5555/synoptic.mandrake"
FAKE_PMID = "31415926"
FAKE_TITLE = "Mandrake alkaloids and surgical sleep"
_FAKE_WORK = {"title": FAKE_TITLE, "year": 1999, "journal": "Journal of Imaginary Pharmacology"}


def make_v4_database(conn) -> None:
    """Turn a current database back into a Phase 4 (schema v4) one: pages without citation labels."""
    if "label" in {r[1] for r in conn.execute("PRAGMA table_info(pages)")}:
        conn.execute("ALTER TABLE pages DROP COLUMN label")
    conn.commit()
    conn.execute("UPDATE meta SET value = '4' WHERE key = 'schema_version'")  # conn comes from db.connect()
    conn.commit()


def make_v3_database(conn) -> None:
    """Turn a current database back into a Phase 3 (schema v3) one, for migration tests.
    (DROP TABLE removes the table's triggers and indexes and fires no DELETE trigger.)"""
    make_v4_database(conn)
    conn.execute("DROP TABLE IF EXISTS proposals")
    conn.commit()
    conn.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")  # conn comes from db.connect()
    conn.commit()


def make_v2_database(conn) -> None:
    """Turn a current database back into a Phase 2 (schema v2) one, for migration tests."""
    from .db import DOC_META_COLUMNS
    make_v3_database(conn)
    conn.execute("DROP INDEX IF EXISTS documents_citekey")
    for col in DOC_META_COLUMNS:
        conn.execute(f"ALTER TABLE documents DROP COLUMN {col}")
    conn.commit()
    conn.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")  # conn comes from db.connect()
    conn.commit()


class FakeBiblio:
    """A local stand-in for Crossref, OpenAlex and PubMed (one loopback server, three prefixes).

    Records every request (path, query and headers) so tests can prove that only the identifier
    was sent. Use as a context manager; `env()` gives the SYNOPTIC_*_URL overrides.
    """

    def __init__(self):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep test output quiet
                pass

            def do_GET(self):
                import json
                from urllib.parse import parse_qs, unquote, urlsplit
                u = urlsplit(self.path)
                outer.requests.append({"path": unquote(u.path), "query": parse_qs(u.query),
                                       "headers": dict(self.headers), "body_length": int(self.headers.get("Content-Length") or 0)})
                status, body = outer.answer(unquote(u.path), parse_qs(u.query))
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):  # lookups never POST
                outer.requests.append({"path": self.path, "method": "POST"})
                self.send_error(405)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def env(self) -> dict:
        return {"SYNOPTIC_CROSSREF_URL": self.base + "/crossref", "SYNOPTIC_OPENALEX_URL": self.base + "/openalex",
                "SYNOPTIC_PUBMED_URL": self.base + "/pubmed"}

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    @staticmethod
    def _openalex_work(doi: str = FAKE_DOI, title: str = FAKE_TITLE, year: int = 1999) -> dict:
        return {"id": "https://openalex.org/W1", "title": title, "publication_year": year,
                "doi": f"https://doi.org/{doi}", "type": "article", "ids": {"pmid": f"https://pubmed.ncbi.nlm.nih.gov/{FAKE_PMID}"},
                "authorships": [{"author": {"display_name": "Ada Root"}}, {"author": {"display_name": "Ben Leaf"}}],
                "primary_location": {"source": {"display_name": _FAKE_WORK["journal"], "host_organization_name": "Imaginary Press"},
                                     "landing_page_url": f"https://doi.org/{doi}"},
                "biblio": {"volume": "12", "issue": "3", "first_page": "45", "last_page": "67"}}

    def answer(self, path: str, query: dict) -> tuple[int, dict]:
        if path.startswith("/crossref/works/"):
            if path[len("/crossref/works/"):].lower() != FAKE_DOI:
                return 404, {"status": "error", "message": "Resource not found."}
            return 200, {"status": "ok", "message": {
                "DOI": FAKE_DOI, "URL": f"https://doi.org/{FAKE_DOI}", "type": "journal-article",
                "title": [f"<i>{FAKE_TITLE}</i>"], "container-title": [_FAKE_WORK["journal"]],
                "publisher": "Imaginary Press", "volume": "12", "issue": "3", "page": "45-67",
                "issued": {"date-parts": [[1999, 4]]},
                "author": [{"family": "Root", "given": "Ada"}, {"family": "Leaf", "given": "Ben"},
                           {"name": "The Mandrake Consortium"}]}}
        if path.startswith("/openalex/works/doi:"):
            if path[len("/openalex/works/doi:"):].lower() != FAKE_DOI:
                return 404, {"error": "not found"}
            return 200, self._openalex_work()
        if path == "/openalex/works":
            q = " ".join(query.get("filter", [""]))
            if "mandrake" not in q.lower():
                return 200, {"results": []}
            return 200, {"results": [self._openalex_work(),
                                     self._openalex_work("10.5555/synoptic.reprint", FAKE_TITLE + " (reprint)", 2004)]}
        if path == "/pubmed/esummary.fcgi":
            pmid = (query.get("id") or [""])[0]
            if pmid != FAKE_PMID:
                return 200, {"result": {"uids": [pmid], pmid: {"uid": pmid, "error": "cannot get document summary"}}}
            return 200, {"result": {"uids": [pmid], pmid: {
                "uid": pmid, "title": FAKE_TITLE + ".", "pubdate": "1999 Apr", "fulljournalname": _FAKE_WORK["journal"],
                "source": "J Imag Pharmacol", "volume": "12", "issue": "3", "pages": "45-67", "pubtype": ["Journal Article"],
                "authors": [{"name": "Root A", "authtype": "Author"}, {"name": "Leaf B", "authtype": "Author"}],
                "articleids": [{"idtype": "pubmed", "value": pmid}, {"idtype": "doi", "value": FAKE_DOI}]}}}
        return 404, {"error": "unknown path"}

    def everything_sent(self) -> str:
        """All request text the server saw (paths, query values, header values) — for leak checks."""
        parts = []
        for r in self.requests:
            parts.append(r.get("path", ""))
            for vs in (r.get("query") or {}).values():
                parts += vs
            parts += list((r.get("headers") or {}).values())
        return "\n".join(parts)
