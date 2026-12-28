"""Offline tests for Source Hunt: the never-fabricate gate, the audit, clustering, grades, relevance.

Run:  python3 -I -m unittest discover -s scripts/sourcehunt/tests -v   (from the repo root)
No network: fetches are simulated by writing bytes through the same ledger code path.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from sourcehunt import directives, verify  # noqa: E402
from sourcehunt.core import Fetched, Provenance, Record, Run, norm, now_iso, title_in_raw  # noqa: E402


def fake_fetch(run, body: bytes, url="https://api.example.org/q", connector="openalex"):
    """Store bytes exactly as Run.fetch would (raw file + ledger entry), without the network."""
    sha = hashlib.sha256(body).hexdigest()
    rel = os.path.join("raw", sha)
    with open(os.path.join(run.dir, rel), "wb") as fh:
        fh.write(body)
    run.ledger[sha] = {"url": url, "status": 200, "retrieved_at": now_iso(), "raw_path": rel, "bytes": len(body), "connector": connector}
    return Fetched(url, 200, body, sha, rel, now_iso(), 1)


def rec(run, f, title, uid=None, connector="openalex", year=1700, **kw):
    return Record(uid=uid or f"{connector}:{abs(hash(title)) % 10**8}", title=title, kind=kw.pop("kind", "book"), year=year,
                  provenance=run.prov(f, connector), **kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sh-test-")
        self.run = Run(self.tmp, "phlogiston", run_id="20260101-000000-abcdef")

    def tearDown(self):
        self.run.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class NeverFabricate(Base):
    def test_record_without_fetched_response_is_rejected(self):
        p = Provenance("openalex", "https://x", 200, now_iso(), "0" * 64, "raw/" + "0" * 64)
        r = Record(uid="openalex:W1", title="Invented treatise on phlogiston", kind="book", year=1650, provenance=p)
        self.assertIsNone(self.run.add_record(r))
        self.assertIn("never-fabricate", self.run.rejected[-1]["reason"])

    def test_title_not_in_response_is_rejected(self):
        f = fake_fetch(self.run, json.dumps({"results": [{"title": "Real title about air"}]}).encode())
        self.assertIsNone(self.run.add_record(rec(self.run, f, "A title the source never returned")))
        self.assertEqual(self.run.rejected[-1]["reason"], "title not found in the saved response")

    def test_real_record_is_admitted(self):
        f = fake_fetch(self.run, json.dumps({"results": [{"title": "Physica subterranea"}]}).encode())
        self.assertIsNotNone(self.run.add_record(rec(self.run, f, "Physica subterranea")))

    def test_greek_and_accents_are_kept(self):
        body = json.dumps({"t": "Μηχανισμός των Αντικυθήρων", "u": "Théorie du phlogistique"}).encode()
        f = fake_fetch(self.run, body)
        self.assertIsNotNone(self.run.add_record(rec(self.run, f, "Μηχανισμός Των Αντικυθήρων")))
        self.assertIsNotNone(self.run.add_record(rec(self.run, f, "Theorie du phlogistique", uid="x:2")))
        self.assertEqual(norm("Μηχανισμός"), "μηχανισμοσ")

    def test_stray_angle_bracket_does_not_hide_titles(self):
        body = json.dumps({"a": "values < 5 were seen", "titles": [{"title": "The Law of Fourfold Lawfulness"}], "b": "x > y"}).encode()
        self.assertTrue(title_in_raw("The Law of Fourfold Lawfulness", body.decode()))

    def test_leads_are_never_records(self):
        self.run.add_lead("Maybe a 1650 manuscript in Prague mentions it", by="agent")
        self.assertEqual(len(self.run.records), 0)
        self.assertEqual(self.run.leads[0]["status"], "unverified lead")


class Audit(Base):
    def _saved(self):
        f = fake_fetch(self.run, json.dumps({"results": [{"title": "Zymotechnia fundamentalis", "year": 1697}]}).encode())
        self.run.add_record(rec(self.run, f, "Zymotechnia fundamentalis", year=1697))
        self.run.save()
        return self.run.dir

    def test_clean_run_passes(self):
        ok, problems, n, m = verify.audit(self._saved())
        self.assertTrue(ok, problems)
        self.assertEqual((n, m), (1, 1))

    def test_tampered_response_is_caught(self):
        d = self._saved()
        sha = next(iter(self.run.ledger))
        with open(os.path.join(d, "raw", sha), "ab") as fh:
            fh.write(b" ")
        ok, problems, _, _ = verify.audit(d)
        self.assertFalse(ok)
        self.assertTrue(any("altered" in p for p in problems))

    def test_injected_record_is_caught(self):
        d = self._saved()
        with open(os.path.join(d, "run.json")) as fh:
            data = json.load(fh)
        fake = json.loads(json.dumps(data["records"][0]))
        fake.update(uid="openalex:FAKE", title="A convenient source that does not exist")
        data["records"].append(fake)
        with open(os.path.join(d, "run.json"), "w") as fh:
            json.dump(data, fh)
        ok, problems, _, _ = verify.audit(d)
        self.assertFalse(ok)
        self.assertTrue(any("FAKE" in p for p in problems))


class Directives(Base):
    def test_cluster_families_earliest_and_topic(self):
        f = fake_fetch(self.run, json.dumps({"x": ["Experiments on phlogiston", "Experiments on Phlogiston.", "Unrelated air pump",
                                                 "Physica subterranea"]}).encode())
        a = rec(self.run, f, "Experiments on phlogiston", uid="openalex:A", year=1785, identifiers={"doi": "10.1/x"},
                creators=["Henry Cavendish"])
        b = rec(self.run, f, "Experiments on Phlogiston.", uid="crossref:B", connector="crossref", year=1783, identifiers={"doi": "10.1/X"})
        c = rec(self.run, f, "Experiments on phlogiston", uid="ia:C", connector="internet_archive", year=1790, identifiers={"ia": "c"},
                creators=["Cavendish, Henry, 1731-1810"])
        e = rec(self.run, f, "Experiments on phlogiston", uid="ia:E", connector="internet_archive", year=1795, identifiers={"ia": "e"})
        d = rec(self.run, f, "Unrelated air pump", uid="ia:D", connector="internet_archive", year=1700)
        for r in (a, b, c, d, e):
            self.assertIsNotNone(self.run.add_record(r))
        clusters, _ = directives.apply([a, b, c, d, e], ["phlogiston"])
        self.assertNotEqual(a.cluster, e.cluster)                 # short generic title, no author: kept apart
        self.assertEqual(a.cluster, b.cluster)                    # same DOI, case-insensitive
        self.assertEqual(a.cluster, c.cluster)                    # same short title AND same author
        self.assertEqual(sorted(a.scores["families"]), ["archive.org", "doi-graph"])   # openalex+crossref count once
        self.assertTrue(b.scores["earliest_in_work"])             # 1783 is the earliest witness
        self.assertTrue(a.scores["on_topic"])
        self.assertFalse(d.scores["on_topic"])
        self.assertEqual(directives.oldest_first([a, b, c, d])[0].uid, "ia:D")   # oldest first, topic filter is separate

    def test_multiword_topic_needs_all_words(self):
        f = fake_fetch(self.run, json.dumps({"x": ["On the mechanism of the eye", "The Antikythera mechanism"]}).encode())
        eye = rec(self.run, f, "On the mechanism of the eye", uid="c:1", year=1801)
        ak = rec(self.run, f, "The Antikythera mechanism", uid="c:2", year=1959)
        for r in (eye, ak):
            self.run.add_record(r)
        directives.apply([eye, ak], ["Antikythera mechanism"])
        self.assertFalse(eye.scores["on_topic"])
        self.assertTrue(ak.scores["on_topic"])

    def test_obscurity_parts(self):
        f = fake_fetch(self.run, json.dumps({"x": ["Rare thesis", "Famous paper"]}).encode())
        rare = rec(self.run, f, "Rare thesis", uid="osti:1", connector="osti", kind="thesis", cited_by=0, language="de")
        famous = rec(self.run, f, "Famous paper", uid="openalex:2", kind="article", cited_by=50000, language="en")
        for r in (rare, famous):
            self.run.add_record(r)
        directives.apply([rare, famous], ["x"])
        self.assertGreater(rare.scores["obscurity"], 80)
        self.assertLess(famous.scores["obscurity"], 35)


class Grades(unittest.TestCase):
    def c(self, name, result):
        return {"check": name, "result": result, "detail": "", "recheck": ""}

    def test_grades(self):
        g = lambda *cs: verify.grade(list(cs))[0]
        self.assertEqual(g(self.c("independent sources", "pass"), self.c("DOI registered (doi.org)", "pass")), "verified")
        self.assertEqual(g(self.c("independent sources", "pass")), "corroborated")
        self.assertEqual(g(self.c("independent sources", "info"), self.c("library holding (HathiTrust)", "pass")), "registered")
        self.assertEqual(g(self.c("independent sources", "info")), "single-source")
        self.assertEqual(g(self.c("independent sources", "pass"), self.c("retraction", "fail")), "flagged")


if __name__ == "__main__":
    unittest.main()
