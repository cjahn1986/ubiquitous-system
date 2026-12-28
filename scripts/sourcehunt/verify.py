"""Verification: is the source real, is it what it claims to be, and can an outsider re-check it?

Every check records what was asked, of whom, and a public URL anyone can open to repeat it.
Checks never ADD information to a record; they only pass, fail, or stay inconclusive.

Grades (plain words, worst wins):
  flagged        a check failed: retracted, registry disagrees, impossible date
  verified       an independent registry or library confirms it AND >= 2 independent source families found it
  corroborated   >= 2 independent source families found it
  registered     an independent registry or library confirms it (one source family)
  single-source  only the source that returned it vouches for it (still real: its raw response is saved)
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
from datetime import datetime

from .core import FetchError, Run, norm, title_in_raw, searchable, year_of, read_bytes
from .directives import words

enc = urllib.parse.quote


def _check(name, result, detail, url=""):
    return {"check": name, "result": result, "detail": detail, "recheck": url}


def _sim(a, b):
    A, B = set(words(a)), set(words(b))
    return len(A & B) / max(1, len(A | B))


# ---- offline checks: always run -------------------------------------------------------------
def offline_checks(run: Run, r):
    out = [_check("backed by saved response", "pass",
                  f"title found in the {r.provenance.connector} response saved as raw/{r.provenance.response_sha256[:12]}...",
                  r.provenance.request_url)]
    fams = r.scores.get("families") or []
    out.append(_check("independent sources", "pass" if len(fams) >= 2 else "info",
                      f"{len(fams)} independent source famil{'y' if len(fams) == 1 else 'ies'}: {', '.join(fams)}"))
    if r.retracted:
        out.append(_check("retraction", "fail", "the index marks this work as RETRACTED", r.url))
    y, now = r.year, datetime.now().year
    if y is None:
        out.append(_check("date", "info", "no year given by the source"))
    elif y > now:
        out.append(_check("date", "fail", f"year {y} is in the future"))
    elif y < 1450 and r.kind == "book":
        out.append(_check("date", "warn", f"printed book dated {y} (before printing in Europe): manuscript, or a catalogue error?"))
    sp = r.scores.get("editions_span")
    if sp:
        out.append(_check("editions", "info", f"the same work appears dated {sp[0]} to {sp[1]}: earliest is {sp[0]}"))
    if not r.scores.get("on_topic"):
        ia = (r.identifiers or {}).get("ia")
        if ia:
            out.append(_check("on topic", "warn", "the search words are not in the title: the archive matched the scanned text. "
                              "Open the scan searched for it to see the page", f"https://archive.org/details/{ia}?q={enc(run.query)}"))
        else:
            out.append(_check("on topic", "warn", "the search words are not all in the title or summary: a full-text mention, "
                              "which may be a key source or a passing mention. Open it to judge"))
    return out


# ---- network checks: run on the selected records ---------------------------------------------
def doi_resolves(run: Run, doi):
    url = "https://doi.org/api/handles/" + enc(doi, safe="/")
    try:
        f = run.fetch(url, "verify:doi.org", min_gap=0.3)
        ok = f.json().get("responseCode") == 1
        return _check("DOI registered (doi.org)", "pass" if ok else "fail",
                      "doi.org knows this DOI" if ok else "doi.org does not know this DOI", "https://doi.org/" + doi)
    except FetchError as e:
        if "404" in str(e):
            return _check("DOI registered (doi.org)", "fail", "doi.org: handle not found", "https://doi.org/" + doi)
        return _check("DOI registered (doi.org)", "inconclusive", str(e), "https://doi.org/" + doi)


def doi_registry_match(run: Run, r, doi):
    """Compare title and year with the DOI's own registration record (Crossref, else DataCite)."""
    if r.provenance.connector in ("crossref",):
        return None                       # same source: not an independent check
    for name, url, get in (
        ("Crossref", f"https://api.crossref.org/works/{enc(doi, safe='/')}",
         lambda j: ((j.get("message") or {}).get("title") or [""])[0],),
        ("DataCite", f"https://api.datacite.org/dois/{enc(doi, safe='/')}",
         lambda j: (((j.get("data") or {}).get("attributes") or {}).get("titles") or [{}])[0].get("title", ""),),
    ):
        try:
            f = run.fetch(url, "verify:" + name.lower(), min_gap=0.5, tries=2)
        except FetchError:
            continue
        j = f.json()
        t = get(j)
        if name == "Crossref":
            dp = ((j.get("message") or {}).get("issued") or {}).get("date-parts") or [[None]]
            ry = year_of(dp[0][0] if dp and dp[0] else None)
        else:
            ry = year_of(((j.get("data") or {}).get("attributes") or {}).get("publicationYear"))
        s = _sim(r.title, t)
        ydiff = abs((r.year or ry or 0) - (ry or r.year or 0))
        if s >= 0.6 and ydiff <= 1:
            return _check(f"matches {name} record", "pass", f"title similarity {s:.2f}, year {ry}", url)
        if s < 0.3:
            return _check(f"matches {name} record", "fail", f"DOI belongs to a different title: '{t[:120]}'", url)
        return _check(f"matches {name} record", "warn", f"partial match (title similarity {s:.2f}; registry year {ry} vs {r.year})", url)
    return _check("matches DOI registry", "inconclusive", "neither Crossref nor DataCite answered")


def wayback(run: Run, r):
    target = r.url
    if not target or not target.startswith("http"):
        return None
    manual = "https://web.archive.org/web/*/" + target
    if getattr(run, "_wayback_refusals", 0) >= 3:      # Wayback is rate-limiting us: stop asking, say so honestly
        return _check("archived copy (Wayback)", "inconclusive", "skipped: Wayback was rate-limiting this run", manual)
    url = f"https://archive.org/wayback/available?url={enc(target, safe='')}&timestamp=19960101"
    try:
        f = run.fetch(url, "verify:wayback", min_gap=1.5, tries=2)
    except FetchError as e:
        if "429" in str(e):
            run._wayback_refusals = getattr(run, "_wayback_refusals", 0) + 1
        return _check("archived copy (Wayback)", "inconclusive", str(e), manual)
    snap = ((f.json().get("archived_snapshots") or {}).get("closest") or {})
    if snap.get("available"):
        ts = snap.get("timestamp", "")
        return _check("archived copy (Wayback)", "pass",
                      f"an independent archive holds a copy of the page from {ts[:4]}-{ts[4:6]}-{ts[6:8]}", snap.get("url", ""))
    return _check("archived copy (Wayback)", "info", "no Wayback copy of the landing page yet",
                  "https://web.archive.org/web/*/" + target)


def hathitrust(run: Run, r):
    ids = r.identifiers or {}
    for k in ("oclc", "isbn"):
        v = ids.get(k)
        if v:
            url = f"https://catalog.hathitrust.org/api/volumes/brief/{k}/{enc(str(v))}.json"
            try:
                f = run.fetch(url, "verify:hathitrust", min_gap=0.5, tries=2)
            except FetchError as e:
                return _check("library holding (HathiTrust)", "inconclusive", str(e))
            j = f.json()
            recs, items = j.get("records") or {}, j.get("items") or []
            if recs:
                rt = next(iter(recs.values()))
                t = " ".join(rt.get("titles") or [])
                full = sum(1 for i in items if i.get("usRightsString") == "Full view")
                s = _sim(r.title, t)
                res = "pass" if s >= 0.4 else "warn"
                return _check("library holding (HathiTrust)", res,
                              f"{len(items)} scanned volume(s), {full} full view; catalogue title '{t[:100]}' (similarity {s:.2f})",
                              rt.get("recordURL", url))
            return _check("library holding (HathiTrust)", "info", f"no HathiTrust volume for {k} {v}", url)
    return None


def grade(checks):
    res = {c["check"]: c["result"] for c in checks}
    fails = [c for c in checks if c["result"] == "fail"]
    if fails:
        return "flagged", "; ".join(c["detail"] for c in fails)[:300]
    registry = any(c["result"] == "pass" and (c["check"].startswith("DOI registered") or c["check"].startswith("matches")
                                              or c["check"].startswith("library holding")) for c in checks)
    corro = res.get("independent sources") == "pass"
    if registry and corro:
        return "verified", "independent registry or library confirms it, and 2+ independent source families found it"
    if corro:
        return "corroborated", "2+ independent source families found it"
    if registry:
        return "registered", "an independent registry or library confirms it"
    return "single-source", "only the source that returned it vouches for it (its raw response is saved)"


OFFLINE = {"backed by saved response", "independent sources", "retraction", "date", "editions", "on topic", "text reuse"}


def reuse_check(found):
    """One check per record from reuse.within_run findings: shared wording with a DIFFERENT work."""
    top = sorted(found, key=lambda f: -f["containment"])[0]
    more = f" (+{len(found) - 1} more)" if len(found) > 1 else ""
    who = {"other": "the other is older: this may copy it, or both copy a third text",
           "this": "this one is older: the other may copy it",
           "same or unknown": "order unknown"}[top["earlier"]]
    return _check("text reuse", "warn",
                  f"{int(top['containment'] * 100)}% of the shorter summary is shared word-for-word with a different work: "
                  f"{top['other_title']!r} ({top['other_year'] or '?'}), uid {top['other']}{more}; {who}. "
                  f"Shared: \u201c{top['passage'][:160]}\u201d", "")


def verify_records(run: Run, records, deep_uids: set):
    from . import reuse
    reused = reuse.within_run(records)
    for r in records:
        checks = offline_checks(run, r)
        if r.uid in reused:
            checks.append(reuse_check(reused[r.uid]))
        # network checks already made in an earlier pass are kept (and not repeated)
        earlier = [c for c in (r.checks or []) if c.get("check") not in OFFLINE]
        if earlier and not all(c.get("result") == "inconclusive" for c in earlier):
            checks += earlier
        elif r.uid in deep_uids:
            doi = (r.identifiers or {}).get("doi")
            if doi:
                checks.append(doi_resolves(run, doi))
                m = doi_registry_match(run, r, doi)
                if m:
                    checks.append(m)
            h = hathitrust(run, r)
            if h:
                checks.append(h)
            w = wayback(run, r)
            if w:
                checks.append(w)
        r.checks = checks
        r.grade, why = grade(checks)
        r.scores["grade_reason"] = why
        run.emit("verify", uid=r.uid, grade=r.grade, why=why, deep=r.uid in deep_uids,
                 checks=[{"check": c["check"], "result": c["result"]} for c in checks])
    # a work's grade applies to all its witnesses: share the best evidence across a cluster
    by = {}
    for r in records:
        by.setdefault(r.cluster, []).append(r)
    order = ["flagged", "verified", "corroborated", "registered", "single-source"]
    for members in by.values():
        if any(m.grade == "flagged" for m in members):
            continue
        best = min((m.grade for m in members), key=order.index)
        for m in members:
            if order.index(best) < order.index(m.grade):
                m.scores["grade_from_work"] = best
                m.grade = best


# ---- audit: anyone can re-run this on a saved run --------------------------------------------
def audit(run_dir: str):
    """Re-hash every saved response and re-find every record in it. Returns (ok, problems)."""
    with open(os.path.join(run_dir, "run.json"), encoding="utf-8") as fh:
        run = json.load(fh)
    problems, cache = [], {}
    for sha, meta in run["ledger"].items():
        p = os.path.join(run_dir, meta["raw_path"])
        if not os.path.exists(p):
            problems.append(f"missing raw response {sha[:12]}")
            continue
        body = read_bytes(p)
        if hashlib.sha256(body).hexdigest() != sha:
            problems.append(f"raw response {sha[:12]} was altered (hash mismatch)")
        cache[sha] = searchable(body.decode("utf-8", "replace"))
    for r in run["records"]:
        sha = r["provenance"]["response_sha256"]
        if sha not in run["ledger"]:
            problems.append(f"{r['uid']}: no ledger entry (fabricated?)")
            continue
        hay = cache.get(sha, "")
        if not title_in_raw(r["title"], hay=hay):
            problems.append(f"{r['uid']}: title not in its saved response")
        if r.get("year") and str(r["year"]) not in hay and r["provenance"]["connector"] not in ("openlibrary",):
            # years can be computed from date-parts arrays; only flag when no digits match at all
            if norm(str(r["year"])) not in hay:
                problems.append(f"{r['uid']}: year {r['year']} not found in its saved response")
    return (not problems), problems, len(run["records"]), len(run["ledger"])
