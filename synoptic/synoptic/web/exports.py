"""Dashboard downloads (Phase 3): citations, provenance report and graph exports. Read-only."""
from __future__ import annotations

import sqlite3

from .. import bridge, cite, provenance
from .render import h

TYPES = {".csl.json": "application/vnd.citationstyles.csl+json; charset=utf-8",
         ".bib": "application/x-bibtex; charset=utf-8", ".md": "text/markdown; charset=utf-8",
         ".json": "application/json; charset=utf-8", ".graphml": "application/graphml+xml; charset=utf-8",
         ".edgelist": "text/plain; charset=utf-8"}
LIBRARY_FILES = ("references.bib", "references.csl.json")
QUESTION_FILES = ("provenance.md", "provenance.json", "references.bib", "references.csl.json") + tuple(
    f"graph-{of}.{fmt}" for of in bridge.GRAPH_KINDS for fmt in bridge.FORMATS)


def _ctype(name: str) -> str:
    return next(t for ext, t in TYPES.items() if name.endswith(ext))


def _refs(conn, name: str, docs) -> str:
    return cite.bibtex(conn, docs) if name == "references.bib" else cite.csl_json(conn, docs)


def library_file(conn: sqlite3.Connection, name: str):
    """(download filename, content type, body) for /library/export/<name>, or None."""
    if name not in LIBRARY_FILES:
        return None
    return f"synoptic-library-{name}", _ctype(name), _refs(conn, name, cite.select_docs(conn))


def question_file(conn: sqlite3.Connection, qid: int, name: str):
    """(download filename, content type, body) for /question/<id>/export/<name>, or None."""
    if name not in QUESTION_FILES:
        return None
    if name.startswith("provenance."):
        rep = provenance.build(conn, qid)
        if rep is None:
            return None
        body = provenance.markdown(rep) if name.endswith(".md") else provenance.as_json(rep)
    elif not conn.execute("SELECT 1 FROM questions WHERE id = ?", (qid,)).fetchone():
        return None
    elif name.startswith("references."):
        body = _refs(conn, name, cite.select_docs(conn, question=qid))
    else:
        of, fmt = name[len("graph-"):].split(".", 1)
        body = bridge.render(bridge.build_graph(conn, of, qid), fmt)
    return f"synoptic-q{qid}-{name}", _ctype(name), body


def library_links() -> str:
    return ("<p class=small>Export the whole library's references (research notes left out): "
            + " · ".join(f"<a href='/library/export/{n}' download>{h(n)}</a>" for n in LIBRARY_FILES) + "</p>")


def question_links(qid: int) -> str:
    base = f"/question/{qid}/export"
    graphs = "".join(
        f"<tr><td>{h(of)}</td><td>" + " · ".join(f"<a href='{base}/graph-{of}.{fmt}' download>{fmt}</a>"
                                                 for fmt in bridge.FORMATS) + "</td></tr>"
        for of in bridge.GRAPH_KINDS)
    return (f"<p>Provenance report (the question's “nutrition label”): "
            f"<a href='{base}/provenance.md' download>Markdown</a> · <a href='{base}/provenance.json' download>JSON</a>"
            f"<br>References for the sources used: <a href='{base}/references.bib' download>BibTeX</a> · "
            f"<a href='{base}/references.csl.json' download>CSL-JSON</a></p>"
            "<table class=small><tr><th>Graph of</th><th>Download (edgelist feeds <code>scripts/patterns.py "
            f"network</code>; GraphML opens in Gephi or yEd)</th></tr>{graphs}</table>"
            f"<p class='small muted'>Run the pattern engine from the command line: <code>syn patterns network "
            f"--question {qid}</code> · <code>syn patterns analogy ENTITY --question {qid}</code>.</p>")
