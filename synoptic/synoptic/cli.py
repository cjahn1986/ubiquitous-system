"""`syn` — the Synoptic command-line gateway."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import textwrap
from pathlib import Path

from . import __version__, bridge, cite, db, extraction, gateway, library, lookup, provenance, queries, synopsis
from .db import CLAIM_KINDS, CSL_TYPES, ENTITY_TYPES, GRADES, PROPOSAL_STATUSES, STANCES, STATUSES

BIB_LABELS = (("doi", "doi"), ("pmid", "pmid"), ("csl_type", "type"), ("container", "in"),
              ("volume", "vol."), ("issue", "no."), ("page_range", "pp."), ("publisher", "publisher"),
              ("url", "url"))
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
                         subsequent_indent=" " * len(indent))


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
        lab = f" ({p['label']})" if p["label"] else ""
        _out(args, dict(p), f"[{d['title']} — page {p['page_no']}{lab}/{d['pages']} via {p['method']}{conf}]\n\n"
                            f"{p['text']}")
        return
    pages = queries.pages(conn, args.doc)
    lines = [f"Document {d['id']}: {d['title']}",
             f"  authors: {d['authors'] or '—'}   year: {d['year'] or '—'}   kind: {d['kind']}",
             f"  sha256:  {d['sha256']}", f"  file:    {d['stored_path'] or '(note)'}   added {d['added_at']}"]
    key = cite.citekeys(conn).get(d["id"])
    lines.append(f"  cite as: @{key}" + ("" if d["citekey"] else "  (generated; set one with `syn doc set "
                                                                f"{d['id']} --citekey KEY`)"))
    bib = [f"{label}: {d[f]}" for f, label in BIB_LABELS if d[f]]
    if bib:
        lines.append("  " + " · ".join(bib))
    if d["notes"]:
        lines.append(f"  notes:   {d['notes']}")
    lines.append("  pages:")
    for p in pages:
        preview = " ".join(p["text"].split())[:70]
        lines.append(f"    {p['page_no']:>3} [{p['method']:<4}] {p['claim_count']} claim(s)  {preview}")
    _out(args, {"document": {**dict(d), "cite_key": key}, "pages": _rows(pages)}, "\n".join(lines))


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
             f"  source: document {c['document_id']} ({c['doc_title']}), page {c['page_no']}"
             + (f" ({queries.page_ref(conn, c['document_id'], c['page_no'])})"
                if not queries.page_ref(conn, c['document_id'], c['page_no']).startswith("p. ") else ""),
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
    origin = extraction.claim_origin(conn, args.id)
    if origin:
        lines.append(f"  from proposal {origin['proposal_id']} by {origin['proposed_by']}"
                     + (f" (batch {origin['batch']})" if origin["batch"] else "")
                     + f", accepted by {origin['accepted_by']}"
                     + (f", edited: {', '.join(origin['edited'])}" if origin["edited"] else ", unchanged"))
    _out(args, {"claim": dict(c), "entities": _rows(ents), "links": links, "origin": origin}, "\n".join(lines))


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


# --------------------------------------------------- Phase 3: metadata, citations, bridge

META_OPTS = (("title", "title"), ("authors", "authors"), ("year", "year"), ("doi", "doi"), ("pmid", "pmid"),
             ("url", "url"), ("container", "container"), ("publisher", "publisher"), ("volume", "volume"),
             ("issue", "issue"), ("pages", "page_range"), ("type", "csl_type"), ("citekey", "citekey"),
             ("notes", "notes"))


def _emit(args, text: str, what: str) -> None:
    """Write an export to -o FILE, or print it."""
    text = text if text.endswith("\n") else text + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"wrote {what} to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def _show(v) -> str:
    return "(empty)" if v in (None, "") else repr(v)


def cmd_doc_set(args):
    fields = {f: getattr(args, opt) for opt, f in META_OPTS if getattr(args, opt) is not None}
    if not fields:
        raise gateway.GatewayError("nothing to change: give at least one field option (see `syn doc set -h`)")
    changes = gateway.set_document_meta(_conn(), args.doc, fields, source="manual", actor=args.actor)
    lines = [f"~ document {args.doc}: {f} {_show(o)} → {_show(n)}" for f, (o, n) in changes.items()]
    _out(args, {"document_id": args.doc, "changes": changes}, "\n".join(lines) or f"= document {args.doc}: no change")


def cmd_cite(args):
    conn = _conn(True)
    if args.question is not None:
        _question_or_fail(conn, args.question)
    docs = cite.select_docs(conn, question=args.question, docs=args.doc,
                            include_notes=args.include_notes or bool(args.doc))
    missing = sorted(set(args.doc or []) - {d["id"] for d in docs})
    if missing:
        raise gateway.GatewayError(f"no document {', '.join(map(str, missing))}")
    if not docs:
        raise gateway.GatewayError("nothing to cite" + (" (the question has no included claims yet)"
                                                        if args.question is not None else ""))
    fmt = "csl-json" if args.json else args.format
    text = cite.bibtex(conn, docs) if fmt == "bibtex" else cite.csl_json(conn, docs)
    _emit(args, text, f"{len(docs)} reference(s) as {fmt}")


def cmd_provenance(args):
    conn = _conn(True)
    rep = provenance.build(conn, args.q)
    if rep is None:
        raise gateway.GatewayError(f"no question {args.q}")
    fmt = "json" if args.json else args.format
    _emit(args, provenance.markdown(rep) if fmt == "md" else provenance.as_json(rep),
          f"provenance report for question {args.q}")


def cmd_export_graph(args):
    g = bridge.build_graph(_conn(True), args.of, args.question)
    _emit(args, bridge.render(g, "json" if args.json else args.format),
          f"{args.of} graph ({len(g.nodes)} nodes, {len(g.edges)} edges)")


def _spec(args) -> dict:
    return bridge.analogy_spec(_conn(True), args.entity, question=args.question, prop=args.prop,
                               include_neighbours=args.include_neighbours)


def cmd_export_analogy(args):
    spec = _spec(args)
    _emit(args, json.dumps(spec, ensure_ascii=False, indent=2), f"analogy.py input for {spec['concept']!r}")


def cmd_patterns_graph(args):
    print(bridge.run_patterns(_conn(True), args.pcmd, of=args.of, question=args.question), end="")


def cmd_patterns_analogy(args):
    spec = _spec(args)
    if not spec["candidates"]:
        raise gateway.GatewayError(f"no candidates: every other entity in scope shares a claim with "
                                   f"{spec['concept']!r} (try --include-neighbours)")
    print(bridge.run_analogy(spec), end="")


def cmd_lookup(args):
    conn = _conn(readonly=not args.apply)
    doc = queries.document(conn, args.doc)
    if doc is None:
        raise gateway.GatewayError(f"no document {args.doc}")
    kind, value = (("doi", args.doi) if args.doi else ("pmid", args.pmid) if args.pmid else ("title", args.title))
    plan = lookup.plan(kind, value, args.source)
    print(plan.describe(), file=sys.stderr, flush=True)
    cands = lookup.run(plan)
    if kind == "title":
        if args.pick is None:
            lines = [f"{i:>2}. {c.summary()}" for i, c in enumerate(cands, 1)]
            lines.append("Nothing written. Run again with --pick N to see the changes candidate N would make.")
            _out(args, [{"pick": i, **c.fields} for i, c in enumerate(cands, 1)], "\n".join(lines))
            return
        if not 1 <= args.pick <= len(cands):
            raise gateway.GatewayError(f"--pick must be between 1 and {len(cands)}")
        chosen = cands[args.pick - 1]
    else:
        chosen = cands[0]
    only = [f.strip() for f in args.only.split(",") if f.strip()] if args.only else None
    changes = lookup.diff(doc, chosen.fields, only=only, fill_only=args.fill_only)
    lines = [f"Proposed by {chosen.source} for document {doc['id']} ({doc['title']}):"]
    lines += [f"  {f:<10} {_show(o)}  →  {_show(n)}" for f, (o, n) in changes.items()]
    applied = {}
    if not changes:
        lines.append("  nothing to change: the stored metadata already matches")
    elif args.apply:
        applied = lookup.apply(conn, doc["id"], changes, chosen.source, actor=args.actor)
        lines.append(f"Applied {len(applied)} change(s) through the gateway; the audit log records "
                     f"source={chosen.source}.")
    else:
        lines.append("Dry run: nothing written. Add --apply to save these changes "
                     "(--only FIELDS or --fill-only to save fewer).")
    _out(args, {"source": chosen.source, "sent": {"kind": plan.kind, "value": plan.value, "hosts": plan.hosts()},
                "proposed": changes, "applied": applied, "found": chosen.fields}, "\n".join(lines))


def cmd_serve(args):
    from .web.server import serve
    _conn(True).close()
    serve(host=args.host, port=args.port, open_browser=args.open, read_only=args.read_only,
          actor=args.actor)


# ----------------------------------------------------- assisted extraction (Phase 4)

def cmd_extract(args):
    conn = _conn(True)
    try:
        text = extraction.worksheet(conn, args.doc, pages=args.pages, question_id=args.question,
                                    batch=args.batch, actor=args.actor or "claude")
    except ValueError as e:
        raise gateway.GatewayError(str(e)) from None
    _emit(args, text, "the extraction worksheet")


def _flag_text(flags: dict) -> str:
    return f"  [flagged: {'; '.join(extraction.flag_lines(flags))}]" if flags else ""


def cmd_propose_add(args):
    conn = _conn()
    pid, flags = gateway.propose_claim(
        conn, document_id=args.doc, page_no=args.page, quote=args.quote, statement=args.statement,
        kind=args.kind, grade=args.grade, entities=args.entity or [], question_id=args.question,
        aspect=args.aspect, rationale=args.rationale, batch=args.batch, actor=args.actor)
    _out(args, {"proposal_id": pid, "flags": flags},
         f"? proposal {pid} pending review (document {args.doc}, page {args.page}){_flag_text(flags)}")


def cmd_propose_import(args):
    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    try:
        defaults, items = extraction.parse_batch(text)
    except extraction.BatchError as e:
        raise gateway.GatewayError(f"nothing imported: {e}") from None
    for key, value in (("document", args.doc), ("batch", args.batch), ("question", args.question)):
        if value is not None:
            defaults[key] = value
    conn = _conn()
    results = gateway.propose_many(conn, items, defaults=defaults, actor=args.actor)
    lines = []
    for r in results:
        if r["status"] == "stored":
            lines.append(f"  {r['index']:>3}. stored as proposal {r['id']}{_flag_text(r['flags'])}")
        elif r["status"] == "duplicate":
            lines.append(f"  {r['index']:>3}. duplicate: {r['reason']}")
        else:
            lines.append(f"  {r['index']:>3}. refused: {r['reason']}")
    counts = {k: sum(1 for r in results if r["status"] == k) for k in ("stored", "duplicate", "refused")}
    flagged = sum(1 for r in results if r.get("flags"))
    summary = (f"{len(results)} item(s): {counts['stored']} stored ({flagged} flagged), "
               f"{counts['duplicate']} duplicate, {counts['refused']} refused."
               + (" Review with `syn proposals` or the dashboard's Review screen." if counts["stored"] else ""))
    _out(args, {"results": results, "summary": counts | {"flagged": flagged}},
         "\n".join(lines + [summary]) if lines else "The batch has no proposals.")
    return 1 if counts["refused"] or counts["duplicate"] else 0


def _proposal_lines(p: dict, full: bool = False) -> list[str]:
    head = (f"#{p['id']} [{p['kind'][:5]} {p['grade']}] {p['status']}"
            + (f" → claim {p['claim_id']}" if p.get("claim_id") else "")
            + f"  {p['statement']}")
    lines = [head, f"      doc {p['document_id']} p.{p['page_no']}: “{' '.join(p['quote'].split())[:90]}”"]
    meta = [f"by {p['proposed_by']}"] + ([f"batch {p['batch']}"] if p["batch"] else [])
    if p["question_id"]:
        meta.append(f"question {p['question_id']}" + (f" / {p['aspect']}" if p["aspect"] else ""))
    lines.append("      " + ", ".join(meta))
    if p["flags"]:
        lines.append("      flagged: " + "; ".join(extraction.flag_lines(p["flags"])))
    if full:
        if p["entity_specs"]:
            lines.append("      entities: " + ", ".join(p["entity_specs"]))
        if p["rationale"]:
            lines.append(_wrap(p["rationale"], "      rationale: "))
        ctx = p.get("context")
        if ctx:
            lines.append(_wrap(f"{ctx['before']}»{ctx['match']}«{ctx['after']}", "      in context: "))
        if p["status"] != "pending":
            lines.append(f"      {p['status']} by {p['decided_by']} at {p['decided_at']}"
                         + (f": {p['decision_note']}" if p["decision_note"] else ""))
        for field, (before, after) in (p.get("edits") or {}).items():
            fmt = (lambda v: ", ".join(gateway.entity_spec(e) for e in v) or "(none)") \
                if field == "entities" else _show
            lines.append(f"      edited {field}: {fmt(before)} → {fmt(after)}")
    return lines


def cmd_proposals(args):
    conn = _conn(True)
    rows = extraction.proposals(conn, status=args.status, document_id=args.doc, batch=args.batch,
                                proposed_by=args.by)
    lines = [l for p in rows for l in _proposal_lines(p)]
    empty = "No pending proposals." if args.status == "pending" else "No proposals match."
    _out(args, rows, "\n".join(lines) if rows else empty)


def cmd_propose_show(args):
    p = extraction.proposal(_conn(True), args.id)
    if p is None:
        raise gateway.GatewayError(f"no proposal {args.id}")
    _out(args, p, "\n".join(_proposal_lines(p, full=True)))


def _decide(args, ids, act, verb: str) -> int:
    conn = _conn()
    done, failed = [], []
    for pid in ids:
        try:
            done.append((pid, act(conn, pid)))
        except gateway.GatewayError as e:
            if len(ids) == 1:
                raise
            failed.append((pid, str(e)))
    lines = [verb(pid, result) for pid, result in done] + [f"! proposal {pid}: {err}" for pid, err in failed]
    _out(args, {"done": [{"proposal_id": pid, "result": r} for pid, r in done],
                "failed": [{"proposal_id": pid, "error": e} for pid, e in failed]}, "\n".join(lines))
    return 2 if failed else 0


def cmd_propose_accept(args):
    edits = {"statement": args.statement, "kind": args.kind, "grade": args.grade, "quote": args.quote,
             "aspect": args.aspect}
    if args.no_entities:
        edits["entities"] = []
    elif args.entity:
        edits["entities"] = args.entity
    if args.question is not None:
        edits["question_id"] = args.question or ""
    edits = {k: v for k, v in edits.items() if v is not None}
    if edits and len(args.ids) > 1:
        raise gateway.GatewayError("edits apply to one proposal at a time; accept the others separately")
    return _decide(args, args.ids,
                   lambda conn, pid: gateway.accept_proposal(conn, pid, edits=edits, note=args.note, actor=args.actor),
                   lambda pid, cid: f"+ proposal {pid} accepted as claim {cid}" + (" (with edits)" if edits else ""))


def cmd_propose_reject(args):
    return _decide(args, args.ids,
                   lambda conn, pid: gateway.reject_proposal(conn, pid, args.reason, actor=args.actor),
                   lambda pid, _: f"- proposal {pid} rejected")


def cmd_propose_withdraw(args):
    return _decide(args, args.ids,
                   lambda conn, pid: gateway.withdraw_proposal(conn, pid, args.reason, actor=args.actor),
                   lambda pid, _: f"- proposal {pid} withdrawn")


def _pct(x) -> str:
    return "—" if x is None else f"{round(100 * x)}%"


def cmd_propose_stats(args):
    rows = extraction.stats(_conn(True))
    if not rows:
        _out(args, [], "No proposals yet.")
        return
    lines = []
    for r in rows:
        label = f"{r['proposed_by']}" + (f" / batch {r['batch']}" if r["batch"] else " (all batches)")
        lines += [label,
                  f"    submitted {r['submitted']}: refused on entry {r['refused']}, duplicates {r['duplicates']}, "
                  f"stored {r['stored']}",
                  f"    accepted {r['accepted']} ({r['accepted_unchanged']} unchanged, {r['accepted_edited']} edited), "
                  f"rejected {r['rejected']}, withdrawn {r['withdrawn']}, pending {r['pending']}",
                  f"    acceptance rate {_pct(r['acceptance_rate'])} · edit rate {_pct(r['edit_rate'])} · "
                  f"refusal rate {_pct(r['refusal_rate'])}"]
        if r["edited_fields"]:
            lines.append("    fields edited: " + ", ".join(f"{k} {v}" for k, v in r["edited_fields"].items()))
        if r["refusal_reasons"]:
            lines.append("    refusals: " + ", ".join(f"{k} {v}" for k, v in r["refusal_reasons"].items()))
    _out(args, rows, "\n".join(lines))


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

    dp = sub.add_parser("doc", help="edit a document's bibliographic metadata")
    dsub = dp.add_subparsers(dest="doc_cmd", required=True, metavar="ACTION")
    sp = add("set", cmd_doc_set, "set a document's title, authors, year, DOI, citekey… (an empty value clears)", dsub)
    sp.add_argument("doc", type=int)
    meta_help = {"authors": "'Family, Given; Family, Given' (one word or {Braced Name} stays whole)",
                 "pages": "page range in the container, e.g. 112-130", "type": "CSL type: " + ", ".join(CSL_TYPES),
                 "citekey": "citation key (unique; letters, digits, _ : . -)", "doi": "10.NNNN/… or a doi.org URL"}
    for opt, _f in META_OPTS:
        sp.add_argument(f"--{opt}", metavar="TEXT", help=meta_help.get(opt))
    sp = add("cite", cmd_cite, "export citations (BibTeX or CSL-JSON) for the library, a question or documents")
    sp.add_argument("--question", type=int); sp.add_argument("--doc", type=int, action="append")
    sp.add_argument("--format", choices=("bibtex", "csl-json"), default="bibtex")
    sp.add_argument("--include-notes", action="store_true", help="also cite research notes")
    sp.add_argument("-o", "--output", metavar="FILE")
    sp = add("provenance", cmd_provenance, "provenance report (evidence profile, claims, gaps, sources, audit)")
    sp.add_argument("q", type=int); sp.add_argument("--format", choices=("md", "json"), default="md")
    sp.add_argument("-o", "--output", metavar="FILE")

    ep = sub.add_parser("export", help="export the library's structure for the pattern engine")
    xsub = ep.add_subparsers(dest="export_cmd", required=True, metavar="WHAT")
    sp = add("graph", cmd_export_graph, "entity, claim or source graph (edgelist for patterns.py, JSON, GraphML)", xsub)
    sp.add_argument("--question", type=int); sp.add_argument("--of", choices=bridge.GRAPH_KINDS, default="entities")
    sp.add_argument("--format", choices=bridge.FORMATS, default="edgelist")
    sp.add_argument("-o", "--output", metavar="FILE")
    sp = add("analogy", cmd_export_analogy, "analogy.py input for an entity (labelled local proxies)", xsub)

    def analogy_args(sp):
        sp.add_argument("entity", help="entity name, alias or id")
        sp.add_argument("--question", type=int); sp.add_argument("--prop", help="mechanism text (default: its assertions)")
        sp.add_argument("--include-neighbours", action="store_true",
                        help="also score entities that already share a claim with it")
    analogy_args(sp); sp.add_argument("-o", "--output", metavar="FILE")

    pp = sub.add_parser("patterns", help="run the repo's scripts/patterns.py or analogy.py on the library")
    psub = pp.add_subparsers(dest="pcmd", required=True, metavar="TEST")
    for name, what in (("network", "hub test of the graph against a random-graph null"),
                       ("powerlaw", "power-law test of the graph's degree sequence")):
        sp = add(name, cmd_patterns_graph, what, psub)
        sp.add_argument("--question", type=int); sp.add_argument("--of", choices=bridge.GRAPH_KINDS, default="entities")
    sp = add("analogy", cmd_patterns_analogy, "rank cross-domain analogy candidates for an entity (hypotheses)", psub)
    analogy_args(sp)

    sp = add("lookup", cmd_lookup, "fetch metadata for a document from Crossref, OpenAlex or PubMed "
                                   "(sends only the identifier; writes only with --apply)")
    sp.add_argument("doc", type=int)
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--doi"); g.add_argument("--pmid"); g.add_argument("--title", help="search OpenAlex by title")
    sp.add_argument("--source", choices=lookup.SOURCES, help="force a service (default: by identifier)")
    sp.add_argument("--pick", type=int, metavar="N", help="choose candidate N of a title search")
    sp.add_argument("--only", metavar="FIELDS", help="comma-separated fields to take, e.g. doi,year")
    sp.add_argument("--fill-only", action="store_true", help="only fill fields that are empty now")
    sp.add_argument("--apply", action="store_true", help="write the changes (otherwise a dry run)")

    sp = add("extract", cmd_extract, "print an extraction worksheet for a document (rules, page texts, "
                                     "existing claims, JSON template) for an extractor to fill in")
    sp.add_argument("doc", type=int)
    sp.add_argument("--pages", help="e.g. 1-3,5 (default: all)")
    sp.add_argument("--question", type=int, help="aim the proposals at a question and its aspects")
    sp.add_argument("--batch", help="batch label (default: docN-YYYYMMDD-HHMM)")
    sp.add_argument("-o", "--output", help="write to FILE instead of printing")

    prop = sub.add_parser("propose", help="propose claims for review; accept, reject or withdraw proposals")
    rsub = prop.add_subparsers(dest="propose_cmd", required=True, metavar="ACTION")
    sp = add("add", cmd_propose_add, "propose one claim (quote-checked; pending until reviewed)", rsub)
    sp.add_argument("--doc", type=int, required=True); sp.add_argument("--page", type=int, required=True)
    sp.add_argument("--quote", required=True, help="verbatim words from the page")
    sp.add_argument("--statement", required=True)
    sp.add_argument("--kind", choices=CLAIM_KINDS, required=True)
    sp.add_argument("--grade", choices=GRADES, type=str.upper, required=True)
    sp.add_argument("--entity", action="append", metavar="NAME[:TYPE[:ROLE]]")
    sp.add_argument("--question", type=int); sp.add_argument("--aspect")
    sp.add_argument("--rationale", help="why the quote supports the statement")
    sp.add_argument("--batch")
    sp = add("import", cmd_propose_import, "load a batch of proposals (JSON) from FILE or - (stdin); "
                                           "reports each item", rsub)
    sp.add_argument("file")
    sp.add_argument("--doc", type=int, help="default document for items that name none")
    sp.add_argument("--batch", help="override the batch label")
    sp.add_argument("--question", type=int, help="default question for items that name none")
    sp = add("show", cmd_propose_show, "show a proposal with its flags and the quote in context", rsub)
    sp.add_argument("id", type=int)
    sp = add("accept", cmd_propose_accept, "accept proposals as claims (owner); optional edits for one", rsub)
    sp.add_argument("ids", type=int, nargs="+", metavar="ID")
    sp.add_argument("--statement"); sp.add_argument("--kind", choices=CLAIM_KINDS)
    sp.add_argument("--grade", choices=GRADES, type=str.upper); sp.add_argument("--quote")
    sp.add_argument("--entity", action="append", metavar="NAME[:TYPE[:ROLE]]", help="replace the entities")
    sp.add_argument("--no-entities", action="store_true", help="accept without entities")
    sp.add_argument("--question", type=int, help="change the target question (0 = none)")
    sp.add_argument("--aspect"); sp.add_argument("--note", help="note on the decision and the inclusion")
    sp = add("reject", cmd_propose_reject, "reject proposals (owner); the rows stay with the reason", rsub)
    sp.add_argument("ids", type=int, nargs="+", metavar="ID"); sp.add_argument("--reason", required=True)
    sp = add("withdraw", cmd_propose_withdraw, "take back your own pending proposals", rsub)
    sp.add_argument("ids", type=int, nargs="+", metavar="ID"); sp.add_argument("--reason", required=True)
    add("stats", cmd_propose_stats, "how the extractors are doing: refusals, acceptances, edits, rejections", rsub)
    sp = add("proposals", cmd_proposals, "list proposals (default: pending)")
    sp.add_argument("--status", choices=PROPOSAL_STATUSES + ("all",), default="pending")
    sp.add_argument("--doc", type=int); sp.add_argument("--batch"); sp.add_argument("--by", help="proposer")

    sp = add("log", cmd_log, "show the audit log"); sp.add_argument("--limit", type=int, default=30)
    sp = add("serve", cmd_serve, "start the dashboard (local only)")
    sp.add_argument("--host", default="127.0.0.1"); sp.add_argument("--port", type=int, default=8765)
    sp.add_argument("--open", action="store_true", help="open it in your browser")
    sp.add_argument("--read-only", action="store_true", help="hide the forms and refuse all writes")
    sp = add("check", cmd_check, "run the acceptance checks for Phases 1-4 (BRIEF.md sections 9, 11, 12 and 13)")
    sp.add_argument("--skip-tests", action="store_true", help="skip the pytest suite")
    sp.add_argument("-v", "--verbose", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        rc = args.func(args)
    except gateway.GatewayError as e:
        print(f"syn: rejected: {e}", file=sys.stderr)
        return 2
    except sqlite3.DatabaseError as e:
        print(f"syn: database refused: {e}", file=sys.stderr)
        return 2
    except lookup.LookupFailed as e:
        print(f"syn: lookup failed: {e}", file=sys.stderr)
        return 2
    except bridge.BridgeUnavailable as e:
        print(f"syn: pattern engine unavailable: {e}", file=sys.stderr)
        return 2
    except bridge.BridgeError as e:
        print(f"syn: pattern engine error: {e}", file=sys.stderr)
        return 2
    except (FileNotFoundError, IsADirectoryError, PermissionError) as e:
        print(f"syn: {e}", file=sys.stderr)
        return 2
    return rc or 0


if __name__ == "__main__":
    sys.exit(main())
