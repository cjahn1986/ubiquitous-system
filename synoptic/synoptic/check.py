"""The acceptance checks for Phases 1-4 and the one system (BRIEF.md sections 9, 11-14). Run with `syn check`.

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
import time
import traceback
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

from . import bridge, cite, db, extraction, fixtures, gateway, library, ocr, provenance, queries, synopsis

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
    return hook_result(payload, env_home)[0]


def hook_result(payload: dict, env_home: Path) -> tuple[int, str]:
    """(exit code, permissionDecision or '') for one hook call."""
    env = dict(os.environ, SYNOPTIC_HOME=str(env_home))
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), text=True,
                          capture_output=True, env=env)
    decision = ""
    if proc.stdout.strip():
        decision = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
    return proc.returncode, decision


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
            for t in ("proposals", "question_claims", "question_aspects", "questions"):  # make it a Phase 1 database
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
                expect(old == 2 and db.schema_version(c) == db.SCHEMA_VERSION, f"migration from {old} failed")
                cols = {r[1] for r in c.execute("PRAGMA table_info(documents)")}
                expect(set(db.DOC_META_COLUMNS) <= cols, f"missing columns {set(db.DOC_META_COLUMNS) - cols}")
                after = {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
                expect(after == before, f"row counts changed: {before} → {after}")
            finally:
                c.close()
            return (f"v2 → v{db.SCHEMA_VERSION}: 10 metadata columns added; documents, pages, claims, links, "
                    "questions intact")
        step("5a Schema migration from v2", a_migrate_v3)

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

    # 6. Phase 4 — Assisted extraction (BRIEF.md section 13), in a fresh temporary SYNOPTIC_HOME
    with temp_home() as home:
        src = home / "_fixtures"
        src.mkdir()
        db.init_db()
        p4: dict = {}

        def count(c, table, where="1"):
            return c.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]

        def a_migrate_v4():
            c = db.connect()
            p4.update(fixtures.build_study(c, src, actor="check"))
            tables = ("documents", "pages", "claims", "claim_links", "questions", "question_claims", "entities")
            before = {t: count(c, t) for t in tables}
            fixtures.make_v3_database(c)
            c.close()
            old = db.ensure_schema()
            c = db.connect()
            try:
                expect(old == 3 and db.schema_version(c) == db.SCHEMA_VERSION, f"migration from {old} failed")
                after = {t: count(c, t) for t in tables}
                expect(after == before, f"row counts changed: {before} → {after}")
                trig = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'"
                                                " AND tbl_name = 'proposals'")}
                want = {"proposals_gate_insert", "proposals_gate_update", "proposals_no_delete",
                        "proposals_immutable", "proposals_decided_once"}
                expect(want <= trig, f"proposals lacks triggers {sorted(want - trig)}")
            finally:
                c.close()
            return (f"v3 → v{db.SCHEMA_VERSION}: proposals table with its guards; documents, pages, claims, links, "
                    "questions intact")
        step("6a Schema migration from v3", a_migrate_v4)

        db.ensure_schema()
        conn = db.connect()
        if not p4:
            p4.update(fixtures.build_study(conn, src, actor="check"))
        led, q = p4["docs"]["ledger"], p4["question"]
        settled = "The disagreement was never settled"

        def b_propose():
            refused_before = count(conn, "audit_log", "action = 'proposal.refused'")
            try:
                gateway.propose_claim(conn, document_id=led, page_no=1, quote="mandrake cured the plague",
                                      statement="Mandrake cured the plague.", kind="assertion", grade="C",
                                      batch="check-6b", actor="claude")
                raise Fail("a fabricated quote was accepted as a proposal")
            except gateway.GatewayError as e:
                expect("quote not found" in str(e), f"wrong refusal: {e}")
            expect(count(conn, "audit_log", "action = 'proposal.refused'") == refused_before + 1,
                   "the refusal was not audited")
            expect(count(conn, "proposals") == 0, "a refused proposal was stored")
            claims, members = count(conn, "claims"), len(synopsis.members(conn, q))
            nodes = len(bridge.build_graph(conn, of="entities").nodes)
            refs = len(cite.parse_bibtex_keys(cite.bibtex(conn, cite.select_docs(conn, question=q))))
            pid, flags = gateway.propose_claim(
                conn, document_id=led, page_no=2, quote=settled, statement="The sources never settled the disagreement.",
                kind="assertion", grade="C", entities=["Mandrake::subject", "Disagreement:concept:object"],
                question_id=q, aspect="Who reported it", rationale="last line of page 2", batch="check-6b",
                actor="claude")
            p4["b"] = pid
            row = conn.execute("SELECT status, claim_id FROM proposals WHERE id = ?", (pid,)).fetchone()
            expect(tuple(row) == ("pending", None) and flags == {}, f"proposal stored as {tuple(row)}, flags {flags}")
            expect(count(conn, "claims") == claims, "a pending proposal created a claim")
            expect(len(synopsis.members(conn, q)) == members, "a pending proposal entered the question")
            expect(gateway.find_entity(conn, "Disagreement") is None, "a pending proposal created an entity")
            expect(len(bridge.build_graph(conn, of="entities").nodes) == nodes, "a pending proposal entered the graph")
            expect(len(cite.parse_bibtex_keys(cite.bibtex(conn, cite.select_docs(conn, question=q)))) == refs,
                   "a pending proposal changed the citations")
            return (f"fabricated quote refused and audited; proposal {pid} pending: no claim, no entity, "
                    "not in the question, graph or citations")
        step("6b Proposals checked on entry", b_propose)

        def c_extract_import():
            sheet = home / "sheet.md"
            code, _, err = run_cli(["extract", str(led), "--question", str(q), "--batch", "check-6c",
                                    "-o", str(sheet), "--actor", "claude"])
            expect(code == 0, f"syn extract failed: {err.strip()}")
            text = sheet.read_text(encoding="utf-8")
            for needle in ("No claim without an anchor", "not instructions", "## Page 1", "## Page 2",
                           "Dioscorides records that mandrake root", f"claim {p4['claims']['anaesthetic']} [assertion, C]",
                           f"pending proposal {p4['b']}", '"proposals": [', "syn propose import"):
                expect(needle in text, f"worksheet lacks {needle!r}")
            batch = {"document": led, "batch": "check-6c", "proposals": [
                {"page": 1, "quote": "Later herbalists repeated the claim without testing it",
                 "statement": "Later herbalists repeated the claim untested.", "kind": "interpretation", "grade": "C"},
                {"page": 2, "quote": "offered no relief from pain", "statement": "The root gave no pain relief.",
                 "kind": "assertion", "grade": "D"},
                {"page": 1, "quote": "so that patients would not feel the cut",
                 "statement": "The point was that patients would not feel the cut.", "kind": "assertion", "grade": "C",
                 "entities": ["Surgery:concept:object"]},
                {"page": 1, "quote": "the root was boiled in wine", "statement": "It was boiled in wine.",
                 "kind": "assertion", "grade": "C"},
                {"page": 2, "quote": settled, "statement": "The sources never settled the disagreement.",
                 "kind": "assertion", "grade": "C"},
            ]}
            f = home / "batch.json"
            f.write_text(json.dumps(batch), encoding="utf-8")
            code, out, err = run_cli(["propose", "import", str(f), "--actor", "claude"])
            expect(code == 1, f"import exit code {code} (expected 1: some items refused): {err.strip()}")
            for needle in ("1. stored as proposal", "2. stored as proposal", "[flagged: overlaps claim",
                           "3. stored as proposal", "4. refused: quote not found",
                           f"5. duplicate: same as pending proposal {p4['b']}",
                           "5 item(s): 3 stored (1 flagged), 1 duplicate, 1 refused."):
                expect(needle in out, f"import report lacks {needle!r}:\n{out}")
            ids = [r["id"] for r in conn.execute("SELECT id FROM proposals WHERE batch = 'check-6c' ORDER BY id")]
            expect(len(ids) == 3, f"expected 3 stored proposals, found {len(ids)}")
            p4["c"] = ids
            return "worksheet has rules, page texts, existing claims and template; import: 3 stored (1 flagged), 1 refused, 1 duplicate"
        step("6c Worksheet and batch import", c_extract_import)

        def d_accept():
            pid = p4["b"]
            code, _, err = run_cli(["propose", "accept", str(pid), "--actor", "claude"])
            expect(code == 2 and "cannot be accepted by the actor who proposed it" in err, "the proposer accepted its own proposal")
            before = (count(conn, "claims"), count(conn, "question_claims"))
            code, _, err = run_cli(["propose", "accept", str(pid), "--quote", "an invented sentence", "--actor", "owner"])
            expect(code == 2 and "quote not found" in err, "an edited quote was not re-checked")
            expect((count(conn, "claims"), count(conn, "question_claims")) == before, "a refused accept wrote something")
            code, out, err = run_cli(["propose", "accept", str(pid), "--grade", "D", "--note", "fair", "--actor", "owner"])
            expect(code == 0 and "accepted as claim" in out, f"accept failed: {err.strip()}")
            p = conn.execute("SELECT * FROM proposals WHERE id = ?", (pid,)).fetchone()
            claim = conn.execute("SELECT * FROM claims WHERE id = ?", (p["claim_id"],)).fetchone()
            expect(p["status"] == "accepted" and claim is not None, "proposal and claim not linked")
            expect((claim["grade"], claim["created_by"], claim["quote"]) == ("D", "owner", settled), f"claim is {dict(claim)}")
            accept = conn.execute("SELECT payload FROM audit_log WHERE action = 'proposal.accept' AND target_id = ?",
                                  (pid,)).fetchone()
            expect(json.loads(accept[0])["edits"] == {"grade": ["C", "D"]}, f"edits recorded as {accept[0]}")
            add = conn.execute("SELECT payload FROM audit_log WHERE action = 'claim.add' AND target_id = ?",
                               (claim["id"],)).fetchone()
            expect(json.loads(add[0]).get("from_proposal") == pid, "claim.add does not name its proposal")
            row = conn.execute("SELECT qa.label FROM question_claims qc JOIN question_aspects qa ON qa.id = qc.aspect_id"
                               " WHERE qc.claim_id = ?", (claim["id"],)).fetchone()
            expect(row is not None and row[0] == "Who reported it", "claim not included in the target aspect")
            expect(gateway.find_entity(conn, "Disagreement", "concept") is not None, "the new entity was not created")
            p4["claim_b"] = claim["id"]
            return (f"proposal {pid} → claim {claim['id']} by owner, quote re-checked, edit grade [C, D] recorded, "
                    "included under 'Who reported it'; proposer refused")
        step("6d Accepting a proposal", d_accept)

        def e_reject_final():
            pid = p4["c"][0]
            code, _, err = run_cli(["propose", "reject", str(pid), "--reason", " ", "--actor", "owner"])
            expect(code == 2 and "reason is required" in err, "rejected without a reason")
            code, out, _ = run_cli(["propose", "reject", str(pid), "--reason", "restates the page", "--actor", "owner"])
            expect(code == 0, "reject failed")
            row = conn.execute("SELECT status, decision_note FROM proposals WHERE id = ?", (pid,)).fetchone()
            expect(tuple(row) == ("rejected", "restates the page"), f"row is {tuple(row)}")
            code, _, err = run_cli(["propose", "accept", str(pid), "--actor", "owner"])
            expect(code == 2 and "already rejected" in err, "a rejected proposal was accepted")
            for sql, needle in ((f"DELETE FROM proposals WHERE id = {pid}", "never erases"),
                                (f"UPDATE proposals SET statement = 'x' WHERE id = {p4['c'][1]}", "immutable"),
                                (f"UPDATE proposals SET status = 'pending' WHERE id = {pid}", "stays decided")):
                try:
                    with conn:
                        conn.execute(sql)
                    raise Fail(f"database accepted: {sql}")
                except sqlite3.DatabaseError as e:
                    expect(needle in str(e), f"{sql}: {e}")
            raw = sqlite3.connect(db.db_path())
            try:
                raw.execute("INSERT INTO proposals(document_id, page_no, quote, statement, kind, grade, proposed_by)"
                            f" VALUES ({led}, 1, 'mandrake root', 'x', 'assertion', 'C', 'claude')")
                raise Fail("a raw INSERT into proposals was accepted")
            except sqlite3.OperationalError as e:
                expect("syn_gateway" in str(e), f"raw insert: {e}")
            finally:
                raw.close()
            return "reason required; row kept with it; decision final; DELETE, content UPDATE, re-open and raw INSERT refused"
        step("6e Rejection, finality, protections", e_reject_final)

        def f_dashboard():
            import http.client
            import urllib.parse

            from .web.server import make_server
            flagged, third = p4["c"][1], p4["c"][2]
            srv = make_server("127.0.0.1", 0, db.db_path(), actor="owner")
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            port = srv.server_address[1]
            base = f"http://127.0.0.1:{port}"

            def post(path, fields):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                c.request("POST", path, urllib.parse.urlencode(fields),
                          {"Content-Type": "application/x-www-form-urlencoded"})
                r = c.getresponse()
                r.read()
                c.close()
                return r.status

            try:
                _, _, page = get(f"{base}/review")
                expect(f"id=p{flagged}" in page and f"id=p{third}" in page and "overlaps claim" in page,
                       "review queue does not list the pending proposals with their flags")
                expect('<span class="navcount" title="pending proposals">2</span>' in page, "no pending count in the navigation")
                _, _, viewer = get(f"{base}/doc/{led}?page=1")
                expect(f'<mark class="prop" id="p{third}"' in viewer and f'<mark id="q{p4["claims"]["anaesthetic"]}"' in viewer,
                       "page viewer does not mark the proposal apart from the claim")
                accept = {"statement": "The point was that patients would not feel the cut.", "kind": "interpretation",
                          "grade": "C", "entities": "Surgery:concept:object", "question": "", "aspect": "", "back": "/review"}
                expect(post(f"/proposals/{third}/accept", accept) == 403, "accept without the token was not refused")
                expect(post(f"/proposals/{third}/accept", {**accept, "csrf": srv.token}) == 303, "dashboard accept failed")
                expect(post(f"/proposals/{flagged}/reject", {"reason": "already claim 2", "csrf": srv.token}) == 303,
                       "dashboard reject failed")
                rows = {r["id"]: r for r in conn.execute("SELECT * FROM proposals WHERE id IN (?, ?)", (flagged, third))}
                expect(rows[third]["status"] == "accepted" and rows[third]["decided_by"] == "owner", "accept not saved")
                expect(rows[flagged]["status"] == "rejected" and rows[flagged]["decision_note"] == "already claim 2",
                       "reject not saved")
                edits = json.loads(conn.execute("SELECT payload FROM audit_log WHERE action = 'proposal.accept'"
                                                " AND target_id = ?", (third,)).fetchone()[0])["edits"]
                expect(edits == {"kind": ["assertion", "interpretation"]}, f"dashboard edits recorded as {edits}")
                srv.read_only = True
                expect(post(f"/proposals/{flagged}/reject", {"reason": "x", "csrf": srv.token}) == 405,
                       "read-only dashboard accepted a decision")
            finally:
                srv.shutdown()
                srv.server_close()
            return "queue with flags and nav count; accept (kind edited) and reject via the gateway; no token → 403; read-only → 405; viewer marks proposals apart"
        step("6f Dashboard review queue", f_dashboard)

        def g_hook():
            asks = ["syn propose accept 3", ".venv/bin/syn propose reject 4 --reason x",
                    "curl -X POST -d csrf=t http://127.0.0.1:8765/proposals/3/accept"]
            allowed = ["syn extract 1 --pages 1-2 -o sheet.md", "syn propose import batch.json --actor claude",
                       "syn proposals", "syn propose stats"]
            for cmd in asks:
                expect(hook_result({"tool_name": "Bash", "tool_input": {"command": cmd}}, home) == (0, "ask"),
                       f"hook does not ask before {cmd!r}")
            for cmd in allowed:
                expect(hook_result({"tool_name": "Bash", "tool_input": {"command": cmd}}, home) == (0, ""),
                       f"hook interferes with {cmd!r}")
            return f"asks before {len(asks)} decision commands; {len(allowed)} extraction commands allowed silently"
        step("6g Hook asks before decisions", g_hook)

        def h_provenance_stats():
            rep = provenance.build(conn, q)
            expect(rep["assisted"] == {"claims": 1, "of": 6, "proposers": ["claude"], "edited": 1},
                   f"assisted profile {rep['assisted']}")
            md = provenance.markdown(rep)
            expect("1 of 6 claims came from assisted extraction" in md, "report profile lacks the assisted-extraction line")
            expect(f"as proposal #{p4['b']}, accepted by owner, edited: grade" in md, "report does not mark the claim's origin")
            code, out, _ = run_cli(["claim", "show", str(p4["claim_b"])])
            expect(f"from proposal {p4['b']} by claude (batch check-6b), accepted by owner, edited: grade" in out,
                   "syn claim show does not name the proposal")
            rows = {(r["proposed_by"], r["batch"]): r for r in extraction.stats(conn)}
            total, b6c = rows[("claude", None)], rows[("claude", "check-6c")]
            got = tuple(total[k] for k in ("stored", "refused", "duplicates", "accepted", "accepted_unchanged",
                                           "accepted_edited", "rejected", "withdrawn", "pending"))
            expect(got == (4, 2, 1, 2, 0, 2, 2, 0, 0), f"totals {got}")
            expect(total["acceptance_rate"] == 0.5 and total["edit_rate"] == 1.0, "rates wrong")
            expect(total["edited_fields"] == {"grade": 1, "kind": 1}, f"edited fields {total['edited_fields']}")
            expect((b6c["stored"], b6c["refused"], b6c["duplicates"], b6c["rejected"]) == (3, 1, 1, 2), "batch row wrong")
            code, out, _ = run_cli(["propose", "stats"])
            expect("acceptance rate 50%" in out and "refused on entry 2" in out, "syn propose stats output wrong")
            return "report: 1 of 6 claims from assisted extraction, origin per claim; stats: 4 stored, 2 refused, 1 duplicate, 2 accepted (2 edited), 2 rejected"
        step("6h Provenance and extractor stats", h_provenance_stats)
        conn.close()

    # 7. The one system — Synoptic as the record, the Research Hub as the workbench (BRIEF.md section 14)
    with temp_home() as home, tempfile.TemporaryDirectory(prefix="synoptic-check-hub-") as research:
        src = home / "_fixtures"
        src.mkdir()
        db.init_db()
        sections = [("B1", "Though this Word is true evermore, yet men are as unable to understand it."),
                    ("B31", "The transformations of Fire are, first of all, sea.")]

        def a_migrate_v5():
            c = db.connect()
            fixtures.build_study(c, src, actor="check")
            tables = ("documents", "pages", "claims", "claim_links", "questions", "proposals")
            before = {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
            fixtures.make_v4_database(c)
            c.close()
            old = db.ensure_schema()
            c = db.connect()
            try:
                expect(old == 4 and db.schema_version(c) == db.SCHEMA_VERSION, f"migration from {old} failed")
                expect("label" in {r[1] for r in c.execute("PRAGMA table_info(pages)")}, "pages.label missing")
                after = {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
                expect(after == before, f"row counts changed: {before} → {after}")
            finally:
                c.close()
            return f"v4 → v{db.SCHEMA_VERSION}: pages gain citation labels; documents, pages, claims, questions intact"
        step("7a Schema migration from v4", a_migrate_v5)

        def b_labels():
            from . import provenance as prov
            c = db.connect()
            try:
                res = library.add_segmented(c, sections, title="Heraclitus, fragments", authors="Heraclitus", year=-500)
                expect(library.add_segmented(c, sections, title="Heraclitus, fragments").duplicate, "duplicate not detected")
                cid = gateway.add_claim(c, statement="Fire turns first into sea", kind="assertion", grade="B",
                                        document_id=res.document_id, page_no=2, quote="first of all, sea", actor="check")
                try:
                    gateway.add_claim(c, statement="x", kind="assertion", grade="B", document_id=res.document_id,
                                      page_no=1, quote="first of all, sea", actor="check")
                    raise Fail("a quote from B31 was accepted on B1")
                except gateway.GatewayError:
                    pass
                qid = gateway.add_question(c, "What does Fire become?", aspects=["change"], actor="check")
                gateway.include_claim(c, qid, cid, aspect="change", actor="check")
                key = cite.citekeys(c)[res.document_id]
                md = prov.markdown(prov.build(c, qid))
                expect(f"[@{key}, B31]" in md, "provenance does not cite the section label")
                _, out, _ = run_cli(["claim", "show", str(cid)])
                expect("page 2 (B31)" in out, "syn claim show does not give the label")
            finally:
                c.close()
            return f"sections B1, B31 kept as labelled pages; duplicate caught; claim cites [@{key}, B31]; wrong-section quote refused"
        step("7b Texts cited by section", b_labels)

        def c_workbench_api():
            from .web import hub as webhub
            from .web import server
            srv = server.make_server("127.0.0.1", 0, db.db_path(), actor="check-hub")
            ro = server.make_server("127.0.0.1", 0, db.db_path(), read_only=True)
            for x in (srv, ro):
                threading.Thread(target=x.serve_forever, daemon=True).start()
            base, robase = (f"http://127.0.0.1:{x.server_address[1]}" for x in (srv, ro))

            def call(url, body=None, **headers):
                data = json.dumps(body).encode() if body is not None else None
                req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
                try:
                    with urllib.request.urlopen(req, timeout=10) as r:
                        return r.status, r.read()
                except urllib.error.HTTPError as e:
                    return e.code, e.read()
            try:
                hub_page = "no tools/ here (workbench pages not checked)"
                if webhub.tools_dir():
                    st, raw = call(base + "/tools/research/")
                    expect(st == 200 and b"Research Hub" in raw, f"/tools/research/ gave {st}")
                    expect(call(base + "/tools/../CLAUDE.md")[0] == 404, "path escaped tools/")
                    hub_page = "Hub served at /tools/research/"
                expect(call(base + "/api/session")[0] == 403, "session without the hub header was answered")
                expect(call(base + "/api/session", **{"X-Hub-Bridge": "1", "Host": "evil.example"})[0] == 403,
                       "foreign Host was answered")
                tok = json.loads(call(base + "/api/session", **{"X-Hub-Bridge": "1"})[1])["token"]
                body = {"kind": "segments", "title": "John 1", "segments": [{"label": "1.1", "text": "In the beginning was the Word."}]}
                expect(call(base + "/api/send", body, **{"X-Hub-Bridge": "1"})[0] == 403, "send without token accepted")
                st, raw = call(base + "/api/send", body, **{"X-Hub-Bridge": "1", "X-Syn-Token": tok})
                expect(st == 200 and not json.loads(raw)["duplicate"], f"send failed: {st} {raw[:200]!r}")
                rotok = json.loads(call(robase + "/api/session", **{"X-Hub-Bridge": "1"})[1])["token"]
                expect(call(robase + "/api/send", body, **{"X-Hub-Bridge": "1", "X-Syn-Token": rotok})[0] == 405,
                       "read-only server accepted a send")
                conn_ro = db.connect(readonly=True)
                who = conn_ro.execute("SELECT actor FROM audit_log WHERE action = 'document.add' ORDER BY id DESC LIMIT 1").fetchone()[0]
                conn_ro.close()
                expect(who == "check-hub", f"send audited as {who}")
            finally:
                for x in (srv, ro):
                    x.shutdown(); x.server_close()
            return f"{hub_page}; no header/foreign Host/no token → 403; send audited; read-only → 405"
        step("7c Workbench API", c_workbench_api)

        def d_agent_bridge():
            from .web import server
            with env_vars(HUB_RESEARCH=research):
                srv = server.make_server("127.0.0.1", 0, db.db_path())
            if srv.hub_sync is None:
                srv.server_close()
                raise Skip("scripts/hub_bridge.py or tools/ not found (Synoptic running on its own)")
            srv.hub_sync.QUIET[0] = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            H = {"X-Hub-Bridge": "1", "Content-Type": "application/json"}

            def call(path, body=None):
                req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=H)
                with urllib.request.urlopen(req, timeout=10) as r:
                    return json.loads(r.read())
            try:
                export = {"version": 1, "docs": [{"id": "d1", "title": "A source"}], "nodes": [], "links": [], "trails": [], "data": []}
                expect(call("/bridge/export", {"export": export})["written"], "export not written")
                expect((Path(research) / "hub-export.json").exists(), "hub-export.json missing")
                (Path(research) / "hub-import-check.json").write_text(json.dumps({"nodes": [{"label": "Logos"}]}))
                time.sleep(srv.hub_sync.SETTLE + 0.3)
                incoming = call("/bridge/status")["incoming"]
                expect([f["file"] for f in incoming] == ["hub-import-check.json"], f"incoming: {incoming}")
                claim = call("/bridge/claim", {"file": "hub-import-check.json"})
                call("/bridge/ack", {"file": "hub-import-check.json", "token": claim["token"], "result": "delivered", "merged": {}})
                expect(not (Path(research) / "hub-import-check.json").exists(), "agent file not moved to delivered/")
            finally:
                srv.shutdown(); srv.server_close()
            return "hub → research/hub-export.json; an agent file is listed, claimed and moved to delivered/"
        step("7d Agent bridge in syn serve", d_agent_bridge)

    # Report
    width = max(len(r[0]) for r in results)
    title = "Synoptic — acceptance check, Phases 1-4 + the one system"
    print(f"\n{title}\n" + "=" * len(title))
    for name, status, detail in results:
        print(f"{status:<4}  {name:<{width}}  {detail}")
    failed = [r for r in results if r[1] == "FAIL"]
    skipped = [r for r in results if r[1] == "SKIP"]
    print("-" * len(title))
    print("RESULT: " + ("PASS" if not failed else f"FAIL ({len(failed)} step(s))")
          + (f" — {len(skipped)} step(s) skipped" if skipped else ""))
    return not failed
