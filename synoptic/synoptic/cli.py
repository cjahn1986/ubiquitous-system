"""`syn` — the Synoptic command-line gateway."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import textwrap

from . import __version__, db, gateway, library, queries, synopsis
from .db import CLAIM_KINDS, ENTITY_TYPES, GRADES, STANCES, STATUSES

PASSIVE = {"supports": "supported by", "contradicts": "contradicted by",
           "qualifies": "qualified by", "duplicates": "duplicated by"}


def _conn(readonly: bool = False) -> sqlite3.Connection:
    if not db.is_initialized():
        raise gateway.GatewayError(f"no database at {db.db_path()}; run `syn init` first")
    old = db.ensure_schema()
    if old is not None:
        print(f"(database migrated from schema v{old} to v{db.SCHEMA_VERSION})", file=sys.stderr)
    return db.connect(readonly=readonly)


def _rows(rows) -> list[dict]:
    return [dict(r) for r in rows]


def _out(args, data, human: str) -> None:
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    else:
        print(human)


def _wrap(text: str, indent: str = "    ", width: int = 100) -> str:
    return textwrap.fill(" ".join((text or "").split()), width=width, initial_indent=indent,
                         subsequent_indent=indent)


# ---------------------------------------------------------------- commands

def cmd_init(args):
    path = db.init_db()
    _out(args, {"database": str(path), "library": str(db.library_dir())},
         f"Synoptic database ready: {path}\nLibrary folder:          {db.library_dir()}")


def cmd_add(args):
    conn = _conn()
    results = []
    for f in args.files:
        r = library.ingest(conn, f, title=args.title if len(args.files) == 1 else None,
                           authors=args.authors, year=args.year, notes=args.notes,
                           actor=args.actor, use_ocr=not args.no_ocr)
        results.append({"file": f, **r.__dict__})
    lines = []
    for r in results:
        if r["duplicate"]:
            lines.append(f"= {r['file']}: already in the library as document {r['document_id']} (same SHA-256)")
        else:
            lines.append(f"+ {r['file']}: document {r['document_id']}, {r['pages']} page(s), "
                         f"{r['ocr_pages']} OCR'd")
        lines += [f"  ! {w}" for w in r["warnings"]]
    _out(args, results, "\n".join(lines))


def cmd_note(args):
    conn = _conn()
    text = args.text if args.text != "-" else sys.stdin.read()
    r = library.add_note(conn, text, title=args.title, actor=args.actor)
    _out(args, r.__dict__, (f"= note already stored as document {r.document_id}" if r.duplicate
                            else f"+ note stored as document {r.document_id} (page 1)"))


def cmd_docs(args):
    rows = queries.documents(_conn(True))
    lines = [f"{'ID':>4}  {'PAGES':>5}  {'OCR':>4}  {'CLAIMS':>6}  {'YEAR':>5}  TITLE"]
    for r in rows:
        lines.append(f"{r['id']:>4}  {r['pages']:>5}  {r['ocr_pages']:>4}  {r['claim_count']:>6}  "
                     f"{r['year'] or '':>5}  {r['title']}" + (f" — {r['authors']}" if r["authors"] else ""))
    _out(args, _rows(rows), "\n".join(lines) if rows else "Library is empty. Add files with `syn add FILE`.")


def cmd_show(args):
    conn = _conn(True)
    d = queries.document(conn, args.doc)
    if d is None:
        raise gateway.GatewayError(f"no document {args.doc}")
    if args.page:
        p = queries.page(conn, args.doc, args.page)
        if p is None:
            raise gateway.GatewayError(f"document {args.doc} has no page {args.page}")
        conf = f", OCR confidence {p['ocr_confidence']}" if p["ocr_confidence"] is not None else ""
        _out(args, dict(p), f"[{d['title']} — page {p['page_no']}/{d['pages']} via {p['method']}{conf}]\n\n"
                            f"{p['text']}")
        return
    pages = queries.pages(conn, args.doc)
    lines = [f"Document {d['id']}: {d['title']}",
             f"  authors: {d['authors'] or '—'}   year: {d['year'] or '—'}   kind: {d['kind']}",
             f"  sha256:  {d['sha256']}", f"  file:    {d['stored_path'] or '(note)'}   added {d['added_at']}"]
    if d["notes"]:
        lines.append(f"  notes:   {d['notes']}")
    lines.append("  pages:")
    for p in pages:
        preview = " ".join(p["text"].split())[:70]
        lines.append(f"    {p['page_no']:>3} [{p['method']:<4}] {p['claim_count']} claim(s)  {preview}")
    _out(args, {"document": dict(d), "pages": _rows(pages)}, "\n".join(lines))


def cmd_search(args):
    rows = queries.search(_conn(True), args.query, args.limit)
    lines = [f"doc {r['document_id']} p.{r['page_no']} ({r['title']}): "
             + " ".join(r["snippet"].split()).replace("[[", "«").replace("]]", "»") for r in rows]
    _out(args, _rows(rows), "\n".join(lines) if rows else "No matches.")


def cmd_claim_add(args):
    conn = _conn()
    ents = [gateway.parse_entity_ref(s) for s in args.entity or []]
    cid = gateway.add_claim(conn, statement=args.statement, kind=args.kind, grade=args.grade,
                            document_id=args.doc, page_no=args.page, quote=args.quote,
                            entities=ents, actor=args.actor)
    _out(args, {"claim_id": cid}, f"+ claim {cid} anchored to document {args.doc}, page {args.page}")


def cmd_claim_link(args):
    lid = gateway.link_claims(_conn(), args.a, args.b, args.stance, args.note, actor=args.actor)
    _out(args, {"link_id": lid}, f"+ claim {args.a} {args.stance} claim {args.b}")


def cmd_claim_supersede(args):
    gateway.supersede(_conn(), args.a, args.by, args.reason, actor=args.actor)
    _out(args, {"superseded": args.a, "by": args.by}, f"~ claim {args.a} superseded by claim {args.by}")


def cmd_claim_retract(args):
    gateway.retract(_conn(), args.a, args.reason, actor=args.actor)
    _out(args, {"retracted": args.a}, f"~ claim {args.a} retracted")


def cmd_claim_show(args):
    conn = _conn(True)
    c = queries.claim(conn, args.id)
    if c is None:
        raise gateway.GatewayError(f"no claim {args.id}")
    ents = queries.claim_entities(conn, args.id)
    links = queries.claim_links(conn, args.id)
    lines = [f"Claim {c['id']} [{c['kind']}, grade {c['grade']}, {c['status']}]",
             _wrap(c["statement"], "  "),
             f"  source: document {c['document_id']} ({c['doc_title']}), page {c['page_no']}",
             _wrap("“" + c["quote"] + "”", "  quote: ")]
    if c["status"] != "active":
        lines.append(f"  {c['status']}: {c['status_reason']}"
                     + (f" (by claim {c['superseded_by']})" if c["superseded_by"] else ""))
    if ents:
        lines.append("  entities: " + ", ".join(f"{e['name']} ({e['type']}, {e['role']})" for e in ents))
    for l in links:
        verb = l["stance"] if l["direction"] == "out" else PASSIVE[l["stance"]]
        lines.append(f"  {verb} claim {l['other']}: {l['other_statement'][:80]}")
    lines.append(f"  added {c['created_at']} by {c['created_by']}")
    _out(args, {"claim": dict(c), "entities": _rows(ents), "links": links}, "\n".join(lines))


def cmd_claims(args):
    conn = _conn(True)
    ent_id = None
    if args.entity:
        e = gateway.find_entity(conn, args.entity)
        if e is None:
            raise gateway.GatewayError(f"no entity {args.entity!r}")
        ent_id = e["id"]
    rows = queries.claims(conn, doc=args.doc, entity=ent_id, kind=args.kind, grade=args.grade,
                          status=args.status, text=args.text)
    lines = []
    for r in rows:
        flag = " ⚡" if r["contradictions"] else ""
        st = "" if r["status"] == "active" else f" ({r['status']})"
        lines.append(f"#{r['id']} [{r['kind'][:5]} {r['grade']}]{st}{flag} {r['statement']}")
        lines.append(f"      doc {r['document_id']} p.{r['page_no']}: “{' '.join(r['quote'].split())[:90]}”")
    _out(args, _rows(rows), "\n".join(lines) if rows else "No claims match.")


def cmd_entity_add(args):
    eid = gateway.add_entity(_conn(), args.name, args.type, description=args.description,
                             aliases=args.alias or [], actor=args.actor)
    _out(args, {"entity_id": eid}, f"+ entity {eid}: {args.name} ({args.type})")


def cmd_entity_alias(args):
    gateway.add_alias(_conn(), args.id, args.alias, actor=args.actor)
    _out(args, {"entity_id": args.id, "alias": args.alias}, f"+ alias {args.alias!r} for entity {args.id}")


def cmd_entities(args):
    rows = queries.entities(_conn(True), args.type)
    lines = [f"{r['id']:>4}  {r['type']:<12} {r['claim_count']:>3} claim(s)  {r['name']}"
             + (f"  (aka {r['aliases']})" if r["aliases"] else "") for r in rows]
    _out(args, _rows(rows), "\n".join(lines) if rows else "No entities yet.")


def cmd_entity_show(args):
    conn = _conn(True)
    e = queries.entity(conn, args.id)
    if e is None:
        raise gateway.GatewayError(f"no entity {args.id}")
    cl = queries.claims(conn, entity=args.id)
    co = queries.co_entities(conn, args.id)
    lines = [f"Entity {e['id']}: {e['name']} ({e['type']})"]
    if e["aliases"]:
        lines.append(f"  aka: {e['aliases']}")
    if e["description"]:
        lines.append(_wrap(e["description"], "  "))
    lines.append(f"  claims ({len(cl)}):")
    lines += [f"    #{c['id']} [{c['kind']} {c['grade']} {c['status']}] {c['statement'][:90]}" for c in cl]
    if co:
        lines.append("  appears with: " + ", ".join(f"{x['name']} ({x['shared']})" for x in co))
    _out(args, {"entity": dict(e), "claims": _rows(cl), "co_entities": _rows(co)}, "\n".join(lines))


def cmd_log(args):
    rows = queries.audit(_conn(True), args.limit)
    lines = [f"{r['id']:>5} {r['ts']} {r['actor']:<10} {r['action']:<16} "
             f"{r['target_table'] or ''}#{r['target_id'] or ''}" for r in rows]
    _out(args, _rows(rows), "\n".join(lines) if rows else "Audit log is empty.")


# --------------------------------------------------------------- questions

def cmd_question_add(args):
    qid = gateway.add_question(_conn(), args.title, description=args.description, search_terms=args.terms,
                               aspects=args.aspect or [], actor=args.actor)
    _out(args, {"question_id": qid}, f"+ question {qid}: {args.title}")


def cmd_question_aspect(args):
    aid = gateway.add_aspect(_conn(), args.q, args.label, description=args.description, actor=args.actor)
    _out(args, {"aspect_id": aid}, f"+ aspect {args.label!r} on question {args.q}")


def cmd_question_include(args):
    conn = _conn()
    results = {}
    for cid in args.claims:
        results[cid] = gateway.include_claim(conn, args.q, cid, aspect=args.aspect, note=args.note,
                                             actor=args.actor)
    _out(args, results, "\n".join(f"{'+' if r != 'unchanged' else '='} claim {c} {r}"
                                  + (f" under {args.aspect!r}" if args.aspect and r != "unchanged" else "")
                                  for c, r in results.items()))


def cmd_question_exclude(args):
    gateway.exclude_claim(_conn(), args.q, args.claim, args.reason, actor=args.actor)
    _out(args, {"excluded": args.claim}, f"~ claim {args.claim} excluded from question {args.q} (kept on record)")


def cmd_questions(args):
    rows = synopsis.questions(_conn(True))
    lines = [f"{r['id']:>4}  {r['claim_count']:>3} claim(s)  {r['source_count']:>2} source(s)  "
             f"{r['aspect_count']:>2} aspect(s)  {r['title']}" for r in rows]
    _out(args, _rows(rows), "\n".join(lines) if rows else "No questions yet. Open one with `syn question add`.")


def _question_or_fail(conn, qid):
    q = synopsis.question(conn, qid)
    if q is None:
        raise gateway.GatewayError(f"no question {qid}")
    return q


def _src_label(s: dict) -> str:
    return f"[{s['id']}] {s['title']}" + (f" ({s['year']})" if s["year"] else "")


def cmd_question_show(args):
    conn = _conn(True)
    q = _question_or_fail(conn, args.q)
    g = synopsis.grid(conn, args.q)
    m = synopsis.matrix(conn, args.q)
    t = synopsis.timeline(conn, args.q)
    if args.json:
        cells = [{"aspect_id": a, "document_id": d, "claims": [r["id"] for r in rows]}
                 for (a, d), rows in g.cells.items()]
        print(json.dumps({"question": dict(q), "aspects": g.aspects, "sources": g.sources, "grid": cells,
                          "matrix": [{"a": a, "b": b, **c} for (a, b), c in m.cells.items()],
                          "links": m.links,
                          "timeline": [{"year": y["year"], "sources": [{"document_id": s["source"]["id"],
                                        "claims": [r["id"] for r in s["claims"]]} for s in y["sources"]]}
                                       for y in t]}, ensure_ascii=False, indent=2, default=str))
        return
    lines = [f"Question {q['id']}: {q['title']}"]
    if q["description"]:
        lines.append(_wrap(q["description"], "  "))
    if q["search_terms"]:
        lines.append(f"  search terms: {q['search_terms']}")
    lines.append(f"\nSYNOPSIS — {sum(len(v) for v in g.cells.values())} claim(s) from {len(g.sources)} source(s)")
    for a in g.aspects:
        lines.append(f"\n  ▸ {a['label']}")
        empty = True
        for s in g.sources:
            cell = g.cells.get((a["id"], s["id"]), [])
            if cell:
                empty = False
                lines.append(f"    {_src_label(s)}")
            for r in cell:
                marks = "".join({"contradicts": " ⚡", "supports": " ✓", "qualifies": " ~",
                                 "duplicates": " ="}[x] for x in sorted(g.stances.get(r["id"], ())))
                lines.append(f"      #{r['id']} [{r['kind'][:5]} {r['grade']}]{marks} {r['statement']}")
        if empty:
            lines.append("    (no claims)")
    if len(m.sources) > 1:
        lines.append("\nAGREEMENT / CONTRADICTION (links between sources' claims)")
        any_pair = False
        for i, a in enumerate(m.sources):
            for b in m.sources[i + 1:]:
                c = m.get(a["id"], b["id"])
                if any(c.values()):
                    any_pair = True
                    counts = ", ".join(f"{v} {k}" for k, v in c.items() if v)
                    lines.append(f"  {_src_label(a)}  ↔  {_src_label(b)}: {counts}")
        if not any_pair:
            lines.append("  (no links between different sources yet)")
    lines.append("\nTIMELINE")
    for y in t:
        lines.append(f"  {y['year'] if y['year'] is not None else 'undated'}")
        for s in y["sources"]:
            lines.append(f"    {s['source']['title']}: " + ", ".join(f"#{r['id']}" for r in s["claims"]))
    if not t:
        lines.append("  (no claims yet)")
    _out(args, None, "\n".join(lines))


def cmd_question_gaps(args):
    conn = _conn(True)
    _question_or_fail(conn, args.q)
    gs = synopsis.gaps(conn, args.q)
    lines = [f"{synopsis.GAP_KINDS[g.kind]:<24} {g.message}" for g in gs]
    _out(args, [g.__dict__ for g in gs], "\n".join(lines) if gs else "No gaps found.")


def cmd_serve(args):
    from .web.server import serve
    _conn(True).close()
    serve(host=args.host, port=args.port, open_browser=args.open, read_only=args.read_only,
          actor=args.actor)


def cmd_check(args):
    from .check import run_check
    sys.exit(0 if run_check(run_tests=not args.skip_tests, verbose=args.verbose) else 1)


# ------------------------------------------------------------------ parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="syn", description="Synoptic research platform: the gateway to the database.")
    p.add_argument("--version", action="version", version=f"synoptic {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument("--actor", help="who is writing (default: $SYNOPTIC_ACTOR or your username)")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    def add(name, func, help_, parent=sub):
        sp = parent.add_parser(name, help=help_, parents=[common], description=help_)
        sp.set_defaults(func=func)
        return sp

    add("init", cmd_init, "create the database and library folder")
    sp = add("add", cmd_add, "add file(s) to the library (PDF, image, text); OCR where needed")
    sp.add_argument("files", nargs="+")
    sp.add_argument("--title"); sp.add_argument("--authors"); sp.add_argument("--year", type=int)
    sp.add_argument("--notes"); sp.add_argument("--no-ocr", action="store_true", help="skip OCR")
    sp = add("note", cmd_note, "store a research note as a document (to anchor hypotheses)")
    sp.add_argument("text", help="note text, or - to read stdin"); sp.add_argument("--title", required=True)
    add("docs", cmd_docs, "list documents")
    sp = add("show", cmd_show, "show a document, or one page's text")
    sp.add_argument("doc", type=int); sp.add_argument("--page", type=int)
    sp = add("search", cmd_search, "full-text search across all pages")
    sp.add_argument("query"); sp.add_argument("--limit", type=int, default=20)

    claim = sub.add_parser("claim", help="add, link, supersede, retract or show a claim")
    csub = claim.add_subparsers(dest="claim_cmd", required=True, metavar="ACTION")
    sp = add("add", cmd_claim_add, "add a claim anchored to a verbatim quote on a page", csub)
    sp.add_argument("--doc", type=int, required=True); sp.add_argument("--page", type=int, required=True)
    sp.add_argument("--quote", required=True, help="verbatim words from the page")
    sp.add_argument("--statement", required=True, help="the claim, in your words")
    sp.add_argument("--kind", required=True, choices=CLAIM_KINDS)
    sp.add_argument("--grade", required=True, type=str.upper, choices=GRADES)
    sp.add_argument("--entity", action="append", metavar="NAME[:TYPE[:ROLE]]",
                    help="link an entity (created if TYPE is given and it is new); repeatable")
    sp = add("link", cmd_claim_link, "relate claim A to claim B", csub)
    sp.add_argument("a", type=int); sp.add_argument("b", type=int)
    sp.add_argument("--stance", required=True, choices=STANCES); sp.add_argument("--note")
    sp = add("supersede", cmd_claim_supersede, "mark claim A superseded by claim B", csub)
    sp.add_argument("a", type=int); sp.add_argument("--by", type=int, required=True)
    sp.add_argument("--reason", required=True)
    sp = add("retract", cmd_claim_retract, "retract a claim (it stays in the record)", csub)
    sp.add_argument("a", type=int); sp.add_argument("--reason", required=True)
    sp = add("show", cmd_claim_show, "show one claim with entities and links", csub)
    sp.add_argument("id", type=int)

    sp = add("claims", cmd_claims, "list claims")
    sp.add_argument("--doc", type=int); sp.add_argument("--entity", help="entity name or alias")
    sp.add_argument("--kind", choices=CLAIM_KINDS); sp.add_argument("--grade", type=str.upper, choices=GRADES)
    sp.add_argument("--status", choices=STATUSES); sp.add_argument("--text", help="substring in statement/quote")

    ent = sub.add_parser("entity", help="add an entity, add an alias, or show one")
    esub = ent.add_subparsers(dest="entity_cmd", required=True, metavar="ACTION")
    sp = add("add", cmd_entity_add, "add an entity", esub)
    sp.add_argument("name"); sp.add_argument("--type", required=True, choices=ENTITY_TYPES)
    sp.add_argument("--description"); sp.add_argument("--alias", action="append")
    sp = add("alias", cmd_entity_alias, "add an alias to an entity", esub)
    sp.add_argument("id", type=int); sp.add_argument("alias")
    sp = add("show", cmd_entity_show, "show an entity, its claims and co-occurring entities", esub)
    sp.add_argument("id", type=int)
    sp = add("entities", cmd_entities, "list entities")
    sp.add_argument("--type", choices=ENTITY_TYPES)

    qp = sub.add_parser("question", help="open a research question and gather claims under it")
    qsub = qp.add_subparsers(dest="question_cmd", required=True, metavar="ACTION")
    sp = add("add", cmd_question_add, "open a question", qsub)
    sp.add_argument("title"); sp.add_argument("--description")
    sp.add_argument("--terms", help="full-text query used to find unused sources")
    sp.add_argument("--aspect", action="append", help="aspect label; repeatable")
    sp = add("aspect", cmd_question_aspect, "add an aspect to a question", qsub)
    sp.add_argument("q", type=int); sp.add_argument("label"); sp.add_argument("--description")
    sp = add("include", cmd_question_include, "include claims (or move them to an aspect)", qsub)
    sp.add_argument("q", type=int); sp.add_argument("claims", type=int, nargs="+")
    sp.add_argument("--aspect"); sp.add_argument("--note")
    sp = add("exclude", cmd_question_exclude, "exclude a claim (it stays on record)", qsub)
    sp.add_argument("q", type=int); sp.add_argument("claim", type=int); sp.add_argument("--reason", required=True)
    sp = add("show", cmd_question_show, "synopsis grid, agreement matrix and timeline", qsub)
    sp.add_argument("q", type=int)
    sp = add("gaps", cmd_question_gaps, "what the sources do not (yet) cover", qsub)
    sp.add_argument("q", type=int)
    add("questions", cmd_questions, "list questions")

    sp = add("log", cmd_log, "show the audit log"); sp.add_argument("--limit", type=int, default=30)
    sp = add("serve", cmd_serve, "start the dashboard (local only)")
    sp.add_argument("--host", default="127.0.0.1"); sp.add_argument("--port", type=int, default=8765)
    sp.add_argument("--open", action="store_true", help="open it in your browser")
    sp.add_argument("--read-only", action="store_true", help="hide the forms and refuse all writes")
    sp = add("check", cmd_check, "run the Phase 1 + Phase 2 checks (BRIEF.md sections 9 and 11)")
    sp.add_argument("--skip-tests", action="store_true", help="skip the pytest suite")
    sp.add_argument("-v", "--verbose", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except gateway.GatewayError as e:
        print(f"syn: rejected: {e}", file=sys.stderr)
        return 2
    except sqlite3.DatabaseError as e:
        print(f"syn: database refused: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"syn: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
