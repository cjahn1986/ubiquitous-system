"""The acceptance checks for Phases 1-3 (BRIEF.md sections 9, 11 and 12). Run with `syn check`.

Everything runs in a throwaway SYNOPTIC_HOME, so your real library is never touched.
"""
from __future__ import annotations

import io
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import threading
import traceback
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

from . import bridge, cite, db, fixtures, gateway, library, ocr, provenance, queries, synopsis

PROJECT = Path(__file__).resolve().parents[1]
HOOK = PROJECT / "hooks" / "guard_db_write.py"
TESTS = PROJECT / "tests"


class Fail(AssertionError):
    pass


class Skip(Exception):
    """A step that cannot run here (e.g. an optional package is missing). Not a failure."""


def expect(cond, msg: str):
    if not cond:
        raise Fail(msg)


@contextmanager
def temp_home():
    old = os.environ.get("SYNOPTIC_HOME")
    with tempfile.TemporaryDirectory(prefix="synoptic-check-") as tmp:
        os.environ["SYNOPTIC_HOME"] = tmp
        try:
            yield Path(tmp)
        finally:
            if old is None:
                os.environ.pop("SYNOPTIC_HOME", None)
            else:
                os.environ["SYNOPTIC_HOME"] = old


@contextmanager
def env_vars(**values):
    """Set (or, with None, remove) environment variables for the duration of a block."""
    old = {k: os.environ.get(k) for k in values}
    try:
        for k, v in values.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    """Run a `syn` command in-process and capture what it prints."""
    from . import cli
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def get(url: str) -> tuple[int, dict, str]:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return resp.status, dict(resp.headers), resp.read().decode("utf-8")


def run_hook(payload: dict, env_home: Path) -> int:
    env = dict(os.environ, SYNOPTIC_HOME=str(env_home))
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), text=True,
                          capture_output=True, env=env)
    return proc.returncode


def run_check(run_tests: bool = True, verbose: bool = False) -> bool:
    results: list[tuple[str, str, str]] = []  # (step, PASS/FAIL/SKIP, detail)

    def step(name: str, fn):
        try:
            detail = fn() or ""
            results.append((name, "PASS", detail))
        except Skip as e:
            results.append((name, "SKIP", str(e)))
        except Exception as e:  # noqa: BLE001 - report every failure, keep going
            detail = str(e) if isinstance(e, (Fail, gateway.GatewayError)) else f"{type(e).__name__}: {e}"
            if verbose:
                traceback.print_exc()
            results.append((name, "FAIL", detail))

    # 1. Environment
    def env_python():
        v = sys.version_info
        expect(v >= (3, 11), f"Python {platform.python_version()} found; 3.11+ required")
        return f"Python {platform.python_version()} on {platform.system()} {platform.release()}"
    step("1  Python >= 3.11", env_python)

    def env_tesseract():
        v = ocr.tesseract_version()
        expect(v, "tesseract not found (install it, or set SYNOPTIC_TESSERACT)")
        return f"{v} at {ocr.tesseract_cmd()}"
    step("1  Tesseract OCR", env_tesseract)

    # 2. Test suite
    if run_tests:
        def tests():
            expect(TESTS.exists(), f"tests folder not found at {TESTS}")
            proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(TESTS)],
                                  capture_output=True, text=True, cwd=PROJECT)
            last = (proc.stdout.strip().splitlines() or ["(no output)"])[-1]
            if verbose or proc.returncode:
                print(proc.stdout[-4000:], proc.stderr[-2000:], sep="\n")
            expect(proc.returncode == 0, f"pytest failed: {last}")
            return last
        step("2  Test suite (pytest)", tests)
    else:
        results.append(("2  Test suite (pytest)", "SKIP", "--skip-tests"))

    # 3. End-to-end in a temporary SYNOPTIC_HOME
    with temp_home() as home:
        src = home / "_fixtures"
        src.mkdir()
        db.init_db()
        conn = db.connect()
        state: dict = {}

        def a_text_pdf():
            pdf = fixtures.make_text_pdf(src / "mandrake-ledger.pdf")
            r = library.ingest(conn, pdf, title="The Mandrake Ledger", authors="Anon.", year=1612, actor="check")
            state["pdf"] = r.document_id
            methods = [p["method"] for p in queries.pages(conn, r.document_id)]
            expect(r.pages == 2 and methods == ["text", "text"], f"expected 2 text pages, got {methods}")
            return f"document {r.document_id}: 2 pages via text layer"
        step("3a Ingest text-layer PDF", a_text_pdf)

        def b_scan():
            png = fixtures.make_scan_png(src / "lighthouse-scan.png")
            r = library.ingest(conn, png, title="Lighthouse eyewitness report", actor="check")
            spdf = fixtures.make_scanned_pdf(src / "lighthouse-scan.pdf")
            r2 = library.ingest(conn, spdf, title="Lighthouse report (scanned PDF)", actor="check")
            state["scan"] = r.document_id
            out = []
            for doc_id, label in ((r.document_id, "image"), (r2.document_id, "scanned PDF")):
                pg = queries.page(conn, doc_id, 1)
                expect(pg["method"] == "ocr", f"{label}: page method {pg['method']}, expected ocr")
                missing = [w for w in fixtures.SCAN_EXPECTED_WORDS if w not in pg["text"].lower()]
                expect(not missing, f"{label}: OCR missed {missing}; got {pg['text']!r}")
                out.append(f"{label} conf {pg['ocr_confidence']}")
            return "OCR recovered all expected words (" + ", ".join(out) + ")"
        step("3b Ingest scans with OCR", b_scan)

        def c_duplicate():
            r = library.ingest(conn, src / "mandrake-ledger.pdf", actor="check")
            expect(r.duplicate and r.document_id == state["pdf"], "re-ingest was not detected as a duplicate")
            n = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
            expect(n == 3, f"expected 3 documents, found {n}")
            return f"same SHA-256 → document {r.document_id}, nothing added"
        step("3c Duplicate detection", c_duplicate)

        def d_quote_check():
            c1 = gateway.add_claim(
                conn, statement="Mandrake root was used as a surgical anaesthetic.", kind="assertion", grade="C",
                document_id=state["pdf"], page_no=1, quote="mandrake root was given before surgery",
                entities=[("Mandrake", "organism", "subject"), ("Dioscorides", "person", "mentioned")], actor="check")
            c2 = gateway.add_claim(
                conn, statement="Mandrake only induced sleep; it gave no pain relief.", kind="assertion", grade="D",
                document_id=state["pdf"], page_no=2, quote="offered no relief from pain at all",
                entities=[("Mandrake", None, "subject")], actor="check")
            c3 = gateway.add_claim(
                conn, statement="Green lights were seen over the harbour three nights running.", kind="assertion",
                grade="B", document_id=state["scan"], page_no=1, quote="green flashes over the harbour",
                entities=[("Lighthouse keeper", "person", "subject")], actor="check")
            state.update(c1=c1, c2=c2, c3=c3)
            gateway.link_claims(conn, c2, c1, "contradicts", "sleep vs anaesthesia", actor="check")
            try:
                gateway.add_claim(conn, statement="Fabricated.", kind="assertion", grade="A",
                                  document_id=state["pdf"], page_no=1,
                                  quote="mandrake root cured the plague", actor="check")
            except gateway.GatewayError:
                pass
            else:
                raise Fail("a claim with a quote that is not on the page was ACCEPTED")
            return f"claims {c1}, {c2}, {c3} accepted; fabricated quote rejected"
        step("3d Quote-anchored claims", d_quote_check)

        def e_never_erase():
            c4 = gateway.add_claim(
                conn, statement="Later herbalists repeated the anaesthesia claim untested.", kind="interpretation",
                grade="C", document_id=state["pdf"], page_no=1,
                quote="Later herbalists repeated the claim without testing it", actor="check")
            c5 = gateway.add_claim(
                conn, statement="The herbal tradition copied Dioscorides uncritically.", kind="interpretation",
                grade="C", document_id=state["pdf"], page_no=1,
                quote="Later herbalists repeated the claim", actor="check")
            gateway.supersede(conn, c4, c5, "sharper wording", actor="check")
            gateway.retract(conn, state["c3"], "check: retraction path", actor="check")
            st = {r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM claims")}
            expect(st[c4] == "superseded" and st[state["c3"]] == "retracted", f"lifecycle wrong: {st}")
            for sql in ("DELETE FROM claims", "UPDATE claims SET quote = 'x' WHERE id = 1"):
                try:
                    with conn:
                        conn.execute(sql)
                except sqlite3.DatabaseError:
                    continue
                raise Fail(f"`{sql}` was not rejected")
            raw = sqlite3.connect(db.db_path())  # a connection that bypasses the gateway
            try:
                raw.execute("INSERT INTO entities(name, type) VALUES ('Intruder', 'other')")
                raw.commit()
                raise Fail("a raw (non-gateway) INSERT was accepted")
            except sqlite3.OperationalError as e:
                expect("syn_gateway" in str(e), f"unexpected error {e}")
            finally:
                raw.close()
            return "supersede + retract work; DELETE, content UPDATE and raw INSERT rejected"
        step("3e Never erase", e_never_erase)

        def f_audit():
            n_writes = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
            actions = {r[0] for r in conn.execute("SELECT DISTINCT action FROM audit_log")}
            need = {"document.add", "entity.add", "claim.add", "claim.link", "claim.supersede", "claim.retract"}
            expect(need <= actions, f"audit log missing {need - actions}")
            for sql in ("UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log"):
                try:
                    with conn:
                        conn.execute(sql)
                except sqlite3.DatabaseError:
                    continue
                raise Fail(f"`{sql}` was not rejected")
            return f"{n_writes} entries cover every write type; UPDATE/DELETE rejected"
        step("3f Audit log", f_audit)

        def g_hook():
            expect(HOOK.exists(), f"hook not found at {HOOK}")
            dbf = str(db.db_path())
            blocked = [
                {"tool_name": "Bash", "tool_input": {"command": f"sqlite3 {dbf} \"INSERT INTO claims VALUES (1)\""}},
                {"tool_name": "Write", "tool_input": {"file_path": dbf, "content": "x"}},
                {"tool_name": "Bash", "tool_input": {"command": f"rm {dbf}"}},
            ]
            allowed = [
                {"tool_name": "Bash", "tool_input": {"command": "syn claims --json"}},
                {"tool_name": "Bash", "tool_input": {"command": f"sqlite3 {dbf} \"SELECT count(*) FROM claims\""}},
                {"tool_name": "Write", "tool_input": {"file_path": str(home / "notes.md"), "content": "x"}},
            ]
            for p in blocked:
                expect(run_hook(p, home) == 2, f"hook did not block {p['tool_input']}")
            for p in allowed:
                expect(run_hook(p, home) == 0, f"hook wrongly blocked {p['tool_input']}")
            return f"{len(blocked)} direct writes blocked, {len(allowed)} safe calls allowed"
        step("3g Database-write hook", g_hook)

        def h_dashboard():
            from .web.server import make_server
            srv = make_server("127.0.0.1", 0, db.db_path())
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                checks = {"/library": ["The Mandrake Ledger", "Lighthouse eyewitness report"],
                          "/claims": ["surgical anaesthetic", "stance-contradicts"],
                          "/entities": ["Mandrake", "Dioscorides"],
                          f"/doc/{state['pdf']}?page=1": ["<mark", "mandrake root was given"],
                          "/library?q=lighthouse": ["<mark>"]}
                for path, needles in checks.items():
                    with urllib.request.urlopen(base + path, timeout=10) as resp:
                        expect(resp.status == 200, f"{path} returned {resp.status}")
                        body = resp.read().decode("utf-8")
                    for n in needles:
                        expect(n in body, f"{path} does not show {n!r}")
            finally:
                srv.shutdown()
                srv.server_close()
            return "/library, /claims, /entities, page viewer and search return 200 with the data"
        step("3h Dashboard screens", h_dashboard)
        conn.close()

    # 4. Phase 2 — Synopsis (BRIEF.md section 11), in a fresh temporary SYNOPTIC_HOME
    with temp_home() as home:
        src = home / "_fixtures"
        src.mkdir()

        def a_migrate():
            db.init_db()
            c = db.connect()
            v1_pages = [["A Phase One document.", "This claim about the archive survives the migration intact."],
                        ["Second page of the Phase One document.", "Nothing else of note is written here."]]
            doc = library.ingest(c, fixtures.make_text_pdf(src / "v1.pdf", v1_pages), title="v1 doc",
                                 actor="check").document_id
            gateway.add_claim(c, statement="survives", kind="assertion", grade="C", document_id=doc, page_no=1,
                              quote="survives the migration intact", actor="check")
            for t in ("question_claims", "question_aspects", "questions"):  # make it a Phase 1 database
                c.execute(f"DROP TABLE {t}")
            with c:
                c.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")
            c.close()
            old = db.ensure_schema()
            c = db.connect()
            try:
                expect(old == 1 and db.schema_version(c) == db.SCHEMA_VERSION, f"migration from {old} failed")
                expect(c.execute("SELECT statement FROM claims").fetchone()[0] == "survives", "claim lost")
                expect(c.execute("SELECT count(*) FROM pages").fetchone()[0] == 2, "pages lost")
            finally:
                c.close()
            return f"v1 → v{db.SCHEMA_VERSION}, documents, pages and claims intact"
        step("4a Schema migration from v1", a_migrate)

        conn = db.connect()
        st: dict = {}

        def b_questions():
            st.update(fixtures.build_study(conn, src, actor="check"))
            q, c = st["question"], st["claims"]
            try:
                gateway.include_claim(conn, q, c["retracted"], actor="check")
                raise Fail("a retracted claim was included")
            except gateway.GatewayError:
                pass
            gateway.exclude_claim(conn, q, c["sleep_only"], "check", actor="check")
            row = conn.execute("SELECT status FROM question_claims WHERE claim_id = ?", (c["sleep_only"],)).fetchone()
            expect(row and row[0] == "excluded", "exclusion did not keep the row")
            expect(gateway.include_claim(conn, q, c["sleep_only"], actor="check") == "re-included", "re-include failed")
            n = len(synopsis.members(conn, q))
            expect(n == 5, f"expected 5 included claims, got {n}")
            return f"question {q}: 3 aspects, 5 claims from 3 sources; retracted claim refused; exclude/re-include ok"
        step("4b Questions & inclusions", b_questions)

        def c_grid():
            g = synopsis.grid(conn, st["question"])
            aid = {a["label"]: a["id"] for a in g.aspects}
            d, c = st["docs"], st["claims"]
            cell = lambda a, doc: [r["id"] for r in g.cells.get((aid[a], doc), [])]
            expect(cell("Effect on pain", d["ledger"]) == [c["anaesthetic"], c["sleep_only"]], "ledger cell wrong")
            expect(cell("Effect on pain", d["pharmacology"]) == [c["analgesia"]], "pharmacology cell wrong")
            expect(cell("Dose", d["pharmacology"]) == [c["high_dose"]], "dose cell wrong")
            expect(cell("(unassigned)", d["note"]) == [c["dose_idea"]], "unassigned cell wrong")
            return f"{len(g.aspects)} aspect rows × {len(g.sources)} sources, every claim in its cell"
        step("4c Synopsis grid", c_grid)

        def d_matrix():
            m = synopsis.matrix(conn, st["question"])
            cell = m.get(st["docs"]["ledger"], st["docs"]["pharmacology"])
            expect(cell.get("contradicts") == 1 and cell.get("supports") == 1, f"matrix cell {cell}")
            return "ledger ↔ pharmacology: 1 supports, 1 contradicts"
        step("4d Agreement/contradiction matrix", d_matrix)

        def e_timeline():
            years = [y["year"] for y in synopsis.timeline(conn, st["question"])]
            expect(years == [1612, 1850, None], f"timeline order {years}")
            return "1612 → 1850 → undated"
        step("4e Timeline", e_timeline)

        def f_gaps():
            gs = synopsis.gaps(conn, st["question"])
            kinds = {(g.kind, g.aspect) for g in gs}
            expect(("empty", "Who reported it") in kinds, "empty aspect not reported")
            expect(("single_source", "Dose") in kinds, "single-source aspect not reported")
            unused = [g.refs.get("document_id") for g in gs if g.kind == "unused_source"]
            expect(unused == [st["docs"]["herbal"]], f"unused sources {unused}")
            return f"{len(gs)} gaps incl. empty aspect, single source, unused 'Herbal Notes'"
        step("4f Gap finder", f_gaps)

        def g_dashboard_writes():
            import http.client
            import urllib.parse

            from .web.server import make_server
            srv = make_server("127.0.0.1", 0, db.db_path(), actor="check-dashboard")
            ro = make_server("127.0.0.1", 0, db.db_path(), read_only=True)
            for s in (srv, ro):
                threading.Thread(target=s.serve_forever, daemon=True).start()

            def post(s, path, fields, token=None, host=None):
                c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=10)
                body = urllib.parse.urlencode({**fields, **({"csrf": token} if token else {})})
                hdrs = {"Content-Type": "application/x-www-form-urlencoded"}
                if host:
                    hdrs["Host"] = host
                c.request("POST", path, body, hdrs)
                r = c.getresponse()
                r.read()
                c.close()
                return r.status

            try:
                herb = st["docs"]["herbal"]
                ok = {"doc": herb, "page": 1, "quote": "gathered at night", "statement": "Harvested at night.",
                      "kind": "assertion", "grade": "D", "back": "/library"}
                expect(post(srv, "/claims/new", ok, srv.token) == 303, "valid POST was not accepted")
                last = conn.execute("SELECT actor, action FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
                expect(tuple(last) == ("check-dashboard", "claim.add"), f"not audited: {tuple(last)}")
                before = conn.execute("SELECT count(*) FROM claims").fetchone()[0]
                expect(post(srv, "/claims/new", ok) == 403, "POST without token not refused")
                expect(post(srv, "/claims/new", ok, srv.token, host="evil.example") == 403, "foreign Host not refused")
                fake = dict(ok, quote="mandrake cured the plague")
                expect(post(srv, "/claims/new", fake, srv.token) == 400, "fabricated quote not rejected")
                expect(post(ro, "/claims/new", ok, ro.token) == 405, "read-only server accepted a POST")
                after = conn.execute("SELECT count(*) FROM claims").fetchone()[0]
                expect(after == before, f"refused requests wrote {after - before} claim(s)")
            finally:
                for s in (srv, ro):
                    s.shutdown()
                    s.server_close()
            return "token POST audited; no token/foreign Host → 403; fake quote → 400; read-only → 405"
        step("4g Dashboard writes", g_dashboard_writes)

        def h_question_screen():
            from .web.server import make_server
            srv = make_server("127.0.0.1", 0, db.db_path())
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{srv.server_address[1]}/question/{st['question']}"
                with urllib.request.urlopen(url, timeout=10) as resp:
                    body = resp.read().decode("utf-8")
                for needle in ("Synopsis", "class=matrix", "class=timeline", "Single source", "Effect on pain"):
                    expect(needle in body, f"question screen lacks {needle!r}")
            finally:
                srv.shutdown()
                srv.server_close()
            return "grid, matrix, timeline and gaps rendered"
        step("4h Question screen", h_question_screen)
        conn.close()

    # 5. Phase 3 — Bridge and provenance (BRIEF.md section 12), in a fresh temporary SYNOPTIC_HOME
    with temp_home() as home:
        src = home / "_fixtures"
        src.mkdir()
        db.init_db()
        p3: dict = {}

        def a_migrate_v3():
            c = db.connect()
            p3.update(fixtures.build_study(c, src, actor="check"))
            tables = ("documents", "pages", "claims", "claim_links", "questions", "question_claims")
            before = {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
            if sqlite3.sqlite_version_info < (3, 35, 0):
                c.close()
                raise Skip(f"SQLite {sqlite3.sqlite_version} cannot drop columns, so no v2 database can be built here")
            fixtures.make_v2_database(c)
            c.close()
            old = db.ensure_schema()
            c = db.connect()
            try:
                expect(old == 2 and db.schema_version(c) == 3, f"migration from {old} failed")
                cols = {r[1] for r in c.execute("PRAGMA table_info(documents)")}
                expect(set(db.DOC_META_COLUMNS) <= cols, f"missing columns {set(db.DOC_META_COLUMNS) - cols}")
                after = {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
                expect(after == before, f"row counts changed: {before} → {after}")
            finally:
                c.close()
            return "v2 → v3: 10 metadata columns added; documents, pages, claims, links, questions intact"
        step("5a Schema migration v2 → v3", a_migrate_v3)

        db.ensure_schema()
        conn = db.connect()
        if not p3:  # 5a failed before building the study
            p3.update(fixtures.build_study(conn, src, actor="check"))
        d, q = p3["docs"], p3["question"]

        def b_doc_set():
            code, out, err = run_cli(["doc", "set", str(d["ledger"]), "--authors", "Anon", "--doi",
                                      "https://doi.org/10.5555/Ledger", "--type", "manuscript", "--actor", "check"])
            expect(code == 0, f"syn doc set failed: {err.strip()}")
            row = conn.execute("SELECT actor, action, payload FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            payload = json.loads(row["payload"])
            expect(row["action"] == "document.meta" and payload["source"] == "manual", f"audit row {tuple(row)}")
            expect(payload["changes"]["doi"] == [None, "10.5555/ledger"], f"audit changes {payload['changes']}")
            code, _, err = run_cli(["doc", "set", str(d["ledger"]), "--doi", "not-a-doi"])
            expect(code == 2 and "not a DOI" in err, "a bad DOI was not rejected")
            expect(run_cli(["doc", "set", str(d["pharmacology"]), "--citekey", "pharm1850"])[0] == 0, "citekey not set")
            code, _, err = run_cli(["doc", "set", str(d["herbal"]), "--citekey", "pharm1850"])
            expect(code == 2 and "already used" in err, "a duplicate citekey was not rejected")
            doi = conn.execute("SELECT doi FROM documents WHERE id = ?", (d["ledger"],)).fetchone()[0]
            expect(doi == "10.5555/ledger", f"a rejected change was written (doi = {doi})")
            return "authors/DOI/type saved with [old, new] + source=manual; bad DOI and duplicate citekey rejected"
        step("5b Metadata via syn doc set", b_doc_set)

        def c_bibtex():
            gateway.set_document_meta(conn, d["herbal"], {"title": "Herbal Notes & Remedies: 100% {raw}_draft",
                                                          "authors": "Culpeper, Nicholas"}, actor="check")
            for season in ("Spring", "Autumn"):  # same author, year and first title word → suffixed keys
                f = src / f"{season.lower()}.txt"
                f.write_text(f"Mandrake in {season}, a short almanac entry about mandrake roots.\n", encoding="utf-8")
                library.ingest(conn, f, title=f"Mandrake in {season}", authors="Anon", year=1700, actor="check")
            keys = cite.citekeys(conn)
            text = cite.bibtex(conn, cite.select_docs(conn))
            parsed = cite.parse_bibtex_keys(text)  # raises on unbalanced braces or duplicate keys
            got = {k for _t, k in parsed}
            expect(r"Herbal Notes \& Remedies: 100\% \{raw\}\_draft" in text, "special characters not escaped")
            expect({"anon1700mandrakea", "anon1700mandrakeb"} <= got, f"colliding keys not suffixed: {sorted(got)}")
            expect(keys[d["note"]] not in got, "a research note was exported without --include-notes")
            with_notes = {k for _t, k in cite.parse_bibtex_keys(cite.bibtex(conn, cite.select_docs(conn, include_notes=True)))}
            expect(keys[d["note"]] in with_notes, "--include-notes did not add the note")
            expect(cite.citekeys(conn) == keys and cite.bibtex(conn, cite.select_docs(conn)) == text, "keys not stable")
            return f"{len(parsed)} entries parse back; keys unique, stable, a/b-suffixed; escaping ok; note only on request"
        step("5c BibTeX export", c_bibtex)

        def d_csl():
            items = json.loads(cite.csl_json(conn, cite.select_docs(conn)))
            keys = cite.citekeys(conn)
            for it in items:
                expect({"id", "type", "title"} <= set(it), f"item lacks id/type/title: {it}")
                expect(it["type"] in db.CSL_TYPES, f"invalid CSL type {it['type']}")
            led = next(i for i in items if i["id"] == keys[d["ledger"]])
            expect(led["author"] == [{"literal": "Anon"}] and led["issued"] == {"date-parts": [[1612]]}
                   and led["DOI"] == "10.5555/ledger" and led["type"] == "manuscript", f"ledger item {led}")
            herb = next(i for i in items if i["id"] == keys[d["herbal"]])
            expect(herb["author"] == [{"family": "Culpeper", "given": "Nicholas"}] and "issued" not in herb,
                   f"herbal item {herb}")
            return f"{len(items)} items; id = citekey; author, issued and DOI present where known"
        step("5d CSL-JSON export", d_csl)

        def e_provenance():
            rep = provenance.build(conn, q)
            md = provenance.markdown(rep)
            keys = cite.citekeys(conn)
            members = synopsis.members(conn, q)
            for m in members:
                expect(f"[@{keys[m['document_id']]}, p. {m['page_no']}]" in md, f"claim {m['id']} has no citation")
                expect(" ".join(m["quote"].split()) in md, f"claim {m['id']} has no quote")
            for heading in ("## Evidence profile", "## Claims", "## Open gaps", "## Sources used",
                            "## Library documents not used", "## Audit trail"):
                expect(heading in md, f"report lacks {heading!r}")
            unused = {x["document_id"]: x for x in rep["not_used"]}
            expect(d["herbal"] in unused and unused[d["herbal"]]["matches_search_terms"], "unused herbal not flagged")
            actions = {a["action"] for a in rep["audit_trail"]}
            expect({"claim.add", "question.add", "question.included"} <= actions, f"audit trail {actions}")
            expect(json.loads(provenance.as_json(rep))["question"]["id"] == q, "JSON report broken")
            return (f"{len(members)} claims with [@key, p. N] + quote; profile; {len(rep['gaps'])} gaps; "
                    f"{len(rep['sources_used'])} sources used, {len(rep['not_used'])} not used; "
                    f"{len(rep['audit_trail'])} audit rows")
        step("5e Provenance report", e_provenance)

        def f_graphs():
            fixtures.add_entity_web(conn, src, actor="check")
            g = bridge.build_graph(conn, "entities")
            exp = fixtures.WEB_EXPECTED
            expect((len(g.nodes), len(g.edges)) == (exp["nodes"], exp["edges"]),
                   f"entity graph {len(g.nodes)} nodes / {len(g.edges)} edges, expected {exp['nodes']}/{exp['edges']}")
            text = bridge.render(g, "edgelist")
            legend = {ln.split(" = ")[0][2:] for ln in text.splitlines() if ln.startswith("# E")}
            edges = [ln.split() for ln in text.splitlines() if ln and not ln.startswith("#")]
            expect(legend == set(g.nodes), "edgelist legend does not name every node")
            expect(len(edges) == exp["edges"] and all(len(e) == 3 and e[2].isdigit() and {e[0], e[1]} <= legend
                                                      for e in edges), "edgelist lines are not 'u v weight'")
            data = json.loads(bridge.render(g, "json"))
            expect(len(data["nodes"]) == exp["nodes"] and len(data["links"]) == exp["edges"], "JSON counts wrong")
            root = ET.fromstring(bridge.render(g, "graphml"))
            ns = {"g": "http://graphml.graphdrawing.org/xmlns"}
            expect(len(root.findall(".//g:node", ns)) == exp["nodes"] and len(root.findall(".//g:edge", ns))
                   == exp["edges"], "GraphML counts wrong")
            sg = bridge.build_graph(conn, "sources", q)
            expect(len(sg.nodes) == 3 and [a["weight"] for a in sg.edges.values()] == [2], "question source graph wrong")
            return (f"entities {exp['nodes']} nodes / {exp['edges']} edges (1 isolated); edgelist with legend; "
                    "JSON + GraphML parse; question's source graph 3 nodes / 1 edge")
        step("5f Graph exports", f_graphs)

        def g_patterns():
            try:
                net = bridge.run_patterns(conn, "network")
                ana = bridge.run_analogy(bridge.analogy_spec(conn, "Mandrake"))
            except bridge.BridgeUnavailable as e:
                raise Skip(f"{e} (bridge to scripts/ not tested)") from None
            expect("CAUTION: only 8 nodes" in net and "VERDICT" in net, "network run lacks the caution or verdict")
            ranked = [n for n in fixtures.WEB_EXPECTED["analogy_candidates"] if n in ana]
            expect(len(ranked) == 4 and "NOT true" in ana and "Proxies:" in ana, "analogy output incomplete")
            verdict = next(ln for ln in net.splitlines() if ln.startswith("VERDICT"))
            return f"patterns.py network ran with the small-graph caution ({verdict[9:60]}…); analogy.py ranked 4 non-neighbours"
        step("5g Pattern engine (scripts/)", g_patterns)

        def h_lookup():
            pha = d["pharmacology"]
            with fixtures.FakeBiblio() as fb, env_vars(**fb.env(), SYNOPTIC_CONTACT=None):
                n = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
                code, out, err = run_cli(["lookup", str(pha), "--doi", fixtures.FAKE_DOI])
                expect(code == 0 and "Will send the DOI" in err and "Dry run" in out, f"dry run failed: {err.strip()}")
                expect(conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == n, "the dry run wrote to the log")
                expect(conn.execute("SELECT doi FROM documents WHERE id = ?", (pha,)).fetchone()[0] is None,
                       "the dry run wrote metadata")
                code, out, err = run_cli(["lookup", str(pha), "--pmid", fixtures.FAKE_PMID, "--only", "doi,pmid",
                                          "--apply", "--actor", "check"])
                expect(code == 0 and "Applied 2 change(s)" in out, f"--apply failed: {err.strip() or out}")
                row = conn.execute("SELECT payload FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
                expect(json.loads(row[0])["source"] == "pubmed", "the audit log does not record source=pubmed")
                paths = [r["path"] for r in fb.requests]
                expect(paths == [f"/crossref/works/{fixtures.FAKE_DOI}", "/pubmed/esummary.fcgi"], f"requests {paths}")
                expect(fb.requests[1]["query"]["id"] == [fixtures.FAKE_PMID], "PubMed got more than the PMID")
                sent = fb.everything_sent()
                for secret in ("Mandrake root contains", "Pharmacology", str(home)):
                    expect(secret not in sent, f"the stand-in received library content: {secret!r}")
                expect(all(r["body_length"] == 0 for r in fb.requests), "a request carried a body")
                expect("@" not in fb.requests[0]["headers"].get("User-Agent", ""), "User-Agent carries a contact")
            return "dry run wrote nothing; --apply audited source=pubmed; the stand-in saw only the DOI and PMID"
        step("5h Metadata lookups (local stand-in)", h_lookup)

        def i_dashboard():
            import http.client
            import urllib.parse

            from .web.server import make_server
            srv = make_server("127.0.0.1", 0, db.db_path(), actor="check-dashboard")
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                files = {f"/question/{q}/export/provenance.md": "## Evidence profile",
                         f"/question/{q}/export/references.bib": "@",
                         f"/question/{q}/export/references.csl.json": '"id"',
                         f"/question/{q}/export/graph-entities.edgelist": "# Legend:",
                         f"/question/{q}/export/graph-sources.graphml": "<graphml",
                         "/library/export/references.bib": "anon1700mandrakea"}
                for path, needle in files.items():
                    status, headers, body = get(base + path)
                    expect(status == 200 and headers.get("Content-Disposition", "").startswith("attachment"),
                           f"{path}: {status}, {headers.get('Content-Disposition')}")
                    expect(needle in body, f"{path} lacks {needle!r}")
                _, _, page = get(f"{base}/doc/{d['herbal']}")
                expect(f'action="/docs/{d["herbal"]}/meta"' in page, "document page has no metadata form")

                def post(fields):
                    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
                    c.request("POST", f"/docs/{d['herbal']}/meta", urllib.parse.urlencode(fields),
                              {"Content-Type": "application/x-www-form-urlencoded"})
                    r = c.getresponse()
                    r.read()
                    c.close()
                    return r.status

                form = {"title": "Herbal Notes", "year": "1652", "csl_type": "book", "back": f"/doc/{d['herbal']}"}
                expect(post(form) == 403, "metadata POST without the token was not refused")
                expect(post({**form, "csrf": srv.token}) == 303, "metadata form was not accepted")
                row = conn.execute("SELECT title, year, csl_type FROM documents WHERE id = ?", (d["herbal"],)).fetchone()
                expect(tuple(row) == ("Herbal Notes", 1652, "book"), f"saved {tuple(row)}")
                last = conn.execute("SELECT actor, action FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
                expect(tuple(last) == ("check-dashboard", "document.meta"), f"not audited: {tuple(last)}")
            finally:
                srv.shutdown()
                srv.server_close()
            return f"{len(files)} downloads served as attachments; metadata form saved via the gateway; no token → 403"
        step("5i Dashboard exports & metadata form", i_dashboard)
        conn.close()

    # Report
    width = max(len(r[0]) for r in results)
    title = "Synoptic — acceptance check, Phases 1-3"
    print(f"\n{title}\n" + "=" * len(title))
    for name, status, detail in results:
        print(f"{status:<4}  {name:<{width}}  {detail}")
    failed = [r for r in results if r[1] == "FAIL"]
    skipped = [r for r in results if r[1] == "SKIP"]
    print("-" * len(title))
    print("RESULT: " + ("PASS" if not failed else f"FAIL ({len(failed)} step(s))")
          + (f" — {len(skipped)} step(s) skipped" if skipped else ""))
    return not failed
