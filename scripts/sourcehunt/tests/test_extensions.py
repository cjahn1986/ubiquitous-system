"""Offline tests for the Source Hunt extensions: web-only fetching, re-opening runs, text reuse,
kept network checks, the citation walker, Wikisource/Commons parsing, watches, the console
server's Host check, and sending to Synoptic (against a throwaway library).

Run:  python3 -I -m unittest discover -s scripts/sourcehunt/tests -v   (from the repo root)
No network: Run.fetch is replaced by a router that serves fixture bodies through the real ledger.
The Wikisource/Commons fixtures follow the documented MediaWiki API shapes; they test the parsers,
not the live services.
"""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
sys.path.insert(0, os.path.dirname(__file__))

from sourcehunt import chain, connectors, reuse, verify, watch  # noqa: E402
from sourcehunt.core import FetchError, Record, Run, load_run, reopen  # noqa: E402
from test_sourcehunt import fake_fetch, rec  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def router(routes):
    """A stand-in for Run.fetch: the first route whose key is in the URL answers (saved via the ledger)."""
    def fetch(self, url, connector, **kw):
        if not url.startswith(("http://", "https://")):
            raise FetchError("refused")
        for key, body in routes:
            if key in url:
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                return fake_fetch(self, data, url, connector)
        raise FetchError(f"HTTP 404 (no fixture for {url[:80]})")
    return fetch


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sh-ext-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class WebOnly(Tmp):
    def test_local_files_and_other_schemes_are_refused(self):
        run = Run(self.tmp, "x", run_id="t")
        for url in ("file:///etc/hostname", "ftp://example.org/x", "data:text/plain,hi", "/etc/passwd"):
            with self.assertRaises(FetchError, msg=url):
                run.fetch(url, "web")
        self.assertEqual(run.ledger, {})
        run.close()


class Reopen(Tmp):
    def test_round_trip_keeps_records_edges_leads_and_extra_sections(self):
        run = Run(self.tmp, "phlogiston", run_id="r1")
        f = fake_fetch(run, json.dumps({"t": ["Physica subterranea", "Zymotechnia"]}).encode())
        run.add_record(rec(run, f, "Physica subterranea", uid="a:1"))
        run.edges.append({"from": "a:1", "to": "a:2", "via": "openalex", "rel": "cites"})
        run.keep["chains"] = [{"start": "a:1"}]
        run.add_lead("maybe a 1650 manuscript", by="test")
        run.save({"queries": ["phlogiston"]})
        run.close()
        again, data = reopen(self.tmp, "r1")
        self.assertIn("a:1", again.records)
        self.assertEqual(again.edges[0]["to"], "a:2")
        self.assertEqual(again.keep["chains"][0]["start"], "a:1")
        self.assertEqual(again.leads[0]["status"], "unverified lead")
        self.assertEqual(again.records["a:1"].provenance.response_sha256, run.records["a:1"].provenance.response_sha256)
        again.close()


class TextReuse(Tmp):
    A = ("The mechanism is a geared device that calculated the positions of the sun and moon, predicted eclipses, "
         "and tracked the four-year cycle of athletic games, far beyond anything known for a thousand years after.")

    def test_compare_finds_copied_passage(self):
        c = reuse.compare(self.A, "A blog post. " + self.A[:150] + " Some say aliens built it.")
        self.assertGreater(c["containment"], 0.6)
        self.assertTrue(c["passages"])
        self.assertIn("geared device", c["passages"][0])

    def test_compare_unrelated_is_clean(self):
        c = reuse.compare(self.A, "Phlogiston was the supposed principle of fire released in combustion by every burning body.")
        self.assertEqual(c["shared"], 0)
        self.assertEqual(c["verdict"], "no meaningful shared wording")

    def test_within_run_flags_different_works_only(self):
        run = Run(self.tmp, "x", run_id="t")
        f = fake_fetch(run, json.dumps({"x": ["Copy one", "Copy two", "Same work"]}).encode())
        a = rec(run, f, "Copy one", uid="a", year=2001, snippet=self.A)
        b = rec(run, f, "Copy two", uid="b", year=2010, snippet="Intro. " + self.A)
        c = rec(run, f, "Same work", uid="c", year=2002, snippet=self.A)
        a.cluster, b.cluster, c.cluster = "w1", "w2", "w1"
        found = reuse.within_run([a, b, c])
        self.assertIn("b", found)
        self.assertNotIn("c", [x["other"] for x in found.get("a", [])])   # same cluster: expected to match
        self.assertEqual(found["b"][0]["earlier"], "other")
        run.close()


class KeptNetworkChecks(Tmp):
    def test_refinish_keeps_earlier_network_checks_without_refetching(self):
        run = Run(self.tmp, "x", run_id="t")
        f = fake_fetch(run, json.dumps({"x": ["A work"]}).encode())
        r = rec(run, f, "A work", uid="a", identifiers={"doi": "10.1/x"})
        run.add_record(r)
        r.cluster, r.scores = "a", {"families": ["doi-graph"]}
        r.checks = [{"check": "DOI registered (doi.org)", "result": "pass", "detail": "ok", "recheck": ""}]
        with mock.patch.object(verify, "doi_resolves", side_effect=AssertionError("refetched")):
            verify.verify_records(run, [r], {"a"})
        self.assertEqual(r.grade, "registered")
        self.assertEqual(sum(c["check"] == "DOI registered (doi.org)" for c in r.checks), 1)
        run.close()


def oa(wid, title, year, refs=()):
    return {"id": f"https://openalex.org/{wid}", "display_name": title, "publication_year": year, "type": "article",
            "referenced_works": [f"https://openalex.org/{x}" for x in refs]}


class Chain(Tmp):
    def test_walks_back_oldest_first_and_records_edges(self):
        run = Run(self.tmp, "gears", run_id="c1")
        f = fake_fetch(run, json.dumps({"results": [oa("W1", "Decoding the mechanism", 2006)]}).encode())
        run.add_record(connectors.oa_record(run, f, oa("W1", "Decoding the mechanism", 2006)))
        run.save({"queries": ["gears"]})
        run.close()
        routes = [("/works/W1?", oa("W1", "Decoding the mechanism", 2006, ["W2", "W3"])),
                  ("/works/W2?", oa("W2", "Gears from the Greeks", 1974, ["W4"])),
                  ("/works/W3?", oa("W3", "Eclipse times", 1997)),
                  ("/works/W4?", oa("W4", "Babylonian tablets", 1948)),
                  ("openalex_id:W2|W3", {"results": [oa("W2", "Gears from the Greeks", 1974), oa("W3", "Eclipse times", 1997)]}),
                  ("openalex_id:W4", {"results": [oa("W4", "Babylonian tablets", 1948)]})]
        with mock.patch.object(Run, "fetch", router(routes)):
            run2, summary = chain.walk(self.tmp, "c1", "openalex:W1", depth=2, per=5, verify_n=0)
        edges = {(e["from"], e["to"]) for e in run2.edges}
        self.assertEqual(edges, {("openalex:W1", "openalex:W2"), ("openalex:W1", "openalex:W3"), ("openalex:W2", "openalex:W4")})
        self.assertEqual(summary["oldest_ancestors"][0]["year"], 1948)
        saved = load_run(os.path.join(self.tmp, "c1"))
        self.assertEqual(len(saved["edges"]), 3)
        self.assertEqual(saved["chains"][0]["seed"], "openalex:W1")
        ok, problems, _, _ = verify.audit(os.path.join(self.tmp, "c1"))
        self.assertTrue(ok, problems)

    def test_unresolvable_start_is_reported_not_invented(self):
        run = Run(self.tmp, "x", run_id="c2")
        run.save({"queries": ["x"]})
        run.close()
        with mock.patch.object(Run, "fetch", router([])):
            run2, summary = chain.walk(self.tmp, "c2", "not-a-real-id", depth=1)
        self.assertIsNone(summary["seed"])
        self.assertEqual(run2.edges, [])

    def test_fallback_uid_is_stable(self):
        run = Run(self.tmp, "x", run_id="c3")
        f = fake_fetch(run, json.dumps({"t": "An untitled-id reference"}).encode())
        w = {"title": "An untitled-id reference", "pubYear": "1990"}
        self.assertEqual(chain._epmc_ref_record(run, f, w).uid, chain._epmc_ref_record(run, f, w).uid)
        run.close()


class Wikimedia(Tmp):
    def test_wikisource_year_only_from_title(self):
        body = {"query": {"search": [
            {"pageid": 1, "title": "1911 Encyclopædia Britannica/Combustion", "snippet": "pure <span class=\"searchmatch\">phlogiston</span>"},
            {"pageid": 2, "title": "The New International Encyclopædia/Phlogiston", "snippet": "See Chemistry."}]}}
        run = Run(self.tmp, "phlogiston", run_id="w")
        with mock.patch.object(Run, "fetch", router([("wikisource.org", body)])), \
                mock.patch.dict(os.environ, {"SOURCEHUNT_WIKI_LANGS": "en"}):
            out = connectors.wikisource(run, "phlogiston", {"limit": 5, "relevance": False})
        by = {r.uid: r for r in out}
        self.assertEqual(by["wikisource:en:1"].year, 1911)
        self.assertIsNone(by["wikisource:en:2"].year)
        self.assertEqual(by["wikisource:en:1"].snippet, "pure phlogiston")
        self.assertTrue(all(run.add_record(r) for r in out))      # the gate accepts them
        run.close()

    def test_commons_parses_date_kind_and_busy_error(self):
        page = {"pageid": 9, "title": "File:Phlogiston apparatus 1785.jpg",
                "imageinfo": [{"url": "https://upload.wikimedia.org/x.jpg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:X",
                               "mime": "image/jpeg", "extmetadata": {"DateTimeOriginal": {"value": "<time>1785</time>"},
                                                                     "Artist": {"value": "<a href='#'>Unknown</a>"}}}]}
        run = Run(self.tmp, "phlogiston", run_id="c")
        with mock.patch.object(Run, "fetch", router([("commons.wikimedia.org", {"query": {"pages": {"9": page}}})])):
            out = connectors.commons(run, "phlogiston", {"limit": 5, "relevance": False})
        self.assertEqual((out[0].year, out[0].kind, out[0].title), (1785, "image", "Phlogiston apparatus 1785"))
        self.assertTrue(run.add_record(out[0]))
        busy = {"error": {"code": "cirrussearch-too-busy-error", "info": "Search is currently too busy."}}
        with mock.patch.object(Run, "fetch", router([("commons.wikimedia.org", busy)])), mock.patch("time.sleep"):
            with self.assertRaises(FetchError):
                connectors.commons(run, "phlogiston", {"limit": 5, "relevance": False})
        run.close()


def wrec(uid, cluster, title, year, ids=None, obs=40, on=True):
    return {"uid": uid, "cluster": cluster, "title": title, "year": year, "kind": "book", "url": "",
            "identifiers": ids or {}, "scores": {"earliest_in_work": True, "obscurity": obs, "on_topic": on}}


class Watch(unittest.TestCase):
    def test_diff_new_gone_and_earlier(self):
        old = {"id": "r1", "records": [wrec("a", "a", "Elements of chemistry, in a regular order", 1790, {"doi": "10.1/A"}),
                                       wrec("g", "g", "A work that later vanished from the index", 1900)]}
        new = {"id": "r2", "records": [wrec("a2", "a2", "Elements of chemistry", 1790, {"doi": "10.1/a"}),
                                       wrec("b", "b", "Zymotechnia fundamentalis, a newly found treatise", 1697, obs=75)]}
        d = watch.diff(old, new)
        self.assertEqual([r["uid"] for r in d["new"]], ["b"])        # same DOI (any case) = same work
        self.assertEqual([r["uid"] for r in d["gone"]], ["g"])
        self.assertTrue(d["earlier_found"])
        self.assertEqual((d["earliest_before"], d["earliest_now"]), (1790, 1697))
        self.assertEqual([r["uid"] for r in d["new_rare"]], ["b"])
        self.assertIn("moved back", watch.diff_md("t", d))


class ServerHost(Tmp):
    def test_only_answers_requests_addressed_to_this_machine(self):
        from http.server import ThreadingHTTPServer
        from sourcehunt import server
        with mock.patch.object(server, "RUNS", self.tmp):
            srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                port = srv.server_port

                def get(host):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    c.request("GET", "/api/sources", headers={"Host": host})
                    return c.getresponse().status
                self.assertEqual(get(f"127.0.0.1:{port}"), 200)
                self.assertEqual(get(f"localhost:{port}"), 200)
                self.assertEqual(get(f"evil.example:{port}"), 403)    # a DNS-rebinding page
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                c.request("POST", "/api/hunt", body=b"{}", headers={"Host": f"127.0.0.1:{port}", "Origin": "https://evil.example",
                                                                   "Content-Type": "application/json"})
                self.assertEqual(c.getresponse().status, 403)
            finally:
                srv.shutdown()
                srv.server_close()


def synoptic_available():
    try:
        import pypdf  # noqa: F401
        return os.path.isdir(os.path.join(REPO, "synoptic", "synoptic"))
    except ImportError:
        return False


@unittest.skipUnless(synoptic_available(), "Synoptic or its packages not installed")
class SendToSynoptic(Tmp):
    def test_cards_go_in_through_the_gateway(self):
        from sourcehunt import synoptic_bridge as sb
        home = os.path.join(self.tmp, "synhome")
        env = {"SYNOPTIC_HOME": home}
        with mock.patch.dict(os.environ, env):
            subprocess.run(sb.syn_cmd() + ["init"], check=True, capture_output=True, timeout=120,
                           env={**os.environ, "PYTHONPATH": os.path.join(REPO, "synoptic")})
            run = Run(self.tmp, "phlogiston", run_id="s1")
            f = fake_fetch(run, json.dumps({"t": "Experiments relating to phlogiston"}).encode())
            r = rec(run, f, "Experiments relating to phlogiston", uid="openalex:W9", year=1783,
                    creators=["Henry Cavendish"], snippet="Experiments on the seeming conversion of water into air.")
            run.add_record(r)
            run.save({"queries": ["phlogiston"]})
            run.close()
            dry = sb.send(self.tmp, "s1", ["openalex:W9"], dry=True)
            self.assertEqual(dry[0]["documents"], [])
            with open(dry[0]["files"][0], encoding="utf-8") as fh:
                card = fh.read()
            self.assertIn("CATALOGUE RECORD", card)
            self.assertIn(r.provenance.response_sha256, card)
            res = sb.send(self.tmp, "s1", ["openalex:W9", "not:here"])
        self.assertNotIn("error", res[0], res[0])
        self.assertTrue(res[0]["documents"][0]["document"])
        self.assertEqual(res[1]["error"], "not in this run")
        self.assertEqual(len(load_run(os.path.join(self.tmp, "s1"))["sent"]), 2)


if __name__ == "__main__":
    unittest.main()
