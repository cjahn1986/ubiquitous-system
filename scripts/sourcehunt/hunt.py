"""Run a hunt: all connectors in parallel, then the directives, then verification, then the report."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

from . import directives, verify
from .connectors import CONNECTORS, DEFAULT, FAMILY, INFO, run_connector
from .core import Fetched, Record, Run, now_iso, year_of

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
RUNS = os.path.join(REPO, "research", "runs")


def pick_deep(records, n):
    """Which records get the network checks: oldest works first, then the rarest, then the rest with ids."""
    early = directives.oldest_first(records)
    rare = sorted([r for r in records if r.scores.get("earliest_in_work")], key=lambda r: -r.scores.get("obscurity", 0))
    out, seen = [], set()
    for pool in (early[: n // 2], rare[: n // 2], early):
        for r in pool:
            if len(out) >= n:
                break
            if r.uid not in seen:
                seen.add(r.uid)
                out.append(r.uid)
    return set(out)


def hunt(query, sources=None, also=(), before=None, after=None, limit=25, verify_n=40, relevance=True,
         root=RUNS, listeners=(), run_id=None):
    sources = [s for s in (sources or DEFAULT) if s in CONNECTORS]
    opts = {"limit": max(1, min(int(limit), 100)), "before": before, "after": after, "relevance": relevance}
    run = Run(root, query, {"sources": sources, "also": list(also), **opts, "verify": verify_n}, run_id=run_id)
    run.listeners.extend(listeners)
    queries = [query] + [a for a in also if a and a != query]
    run.emit("run_start", id=run.id, query=query, queries=queries, opts=opts,
             sources=[{"id": s, "name": INFO[s][0], "about": INFO[s][1], "era": INFO[s][2], "family": FAMILY[s]} for s in sources],
             directives=["oldest first", "obscure first", "never fabricate"])
    jobs = [(s, q) for q in queries for s in sources]
    with ThreadPoolExecutor(max_workers=min(8, len(jobs) or 1)) as ex:
        list(ex.map(lambda j: run_connector(j[0], run, j[1], opts), jobs))
    finish(run, queries, verify_n)
    return run


def finish(run: Run, queries, verify_n=40):
    recs = list(run.records.values())
    run.emit("phase", name="analysis", records=len(recs))
    clusters, summary = directives.apply(recs, queries)
    run.emit("analysis", works=len(clusters), records=len(recs), decades=directives.decade_histogram(recs),
             oldest=[{"uid": r.uid, "year": r.year, "title": r.title[:160]} for r in directives.oldest_first(recs)[:10]])
    run.emit("phase", name="verification", deep=min(verify_n, len(recs)))
    verify.verify_records(run, recs, pick_deep(recs, verify_n))
    grades = {}
    for r in recs:
        if r.scores.get("earliest_in_work"):
            grades[r.grade] = grades.get(r.grade, 0) + 1
    extra = {"works": summary, "grades": grades, "finished": now_iso(), "queries": queries}
    run.save(extra)
    with open(os.path.join(run.dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(report(run.save(extra)))
    run.emit("run_done", id=run.id, records=len(recs), works=len(clusters), grades=grades, rejected=len(run.rejected))
    run.close()
    return run


def add_url(run_dir_root, run_id, url, by="agent"):
    """Admit a web page someone found elsewhere (e.g. an agent's web search). The TITLE COMES FROM
    THE FETCHED PAGE, never from the person adding it: nothing typed in becomes a source."""
    import html
    import json
    import re
    d = os.path.join(run_dir_root, run_id)
    data = json.load(open(os.path.join(d, "run.json"), encoding="utf-8"))
    run = Run(run_dir_root, data["query"], data["params"], run_id=run_id)
    run.ledger.update(data["ledger"])
    f: Fetched = run.fetch(url, "web", accept="text/html,application/pdf;q=0.9,*/*;q=0.5", min_gap=0.5)
    txt = f.text()
    meta = lambda n: (re.search(r'<meta[^>]+(?:name|property)=["\']' + n + r'["\'][^>]+content=["\']([^"\']+)', txt, re.I) or
                      re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\']' + n + r'["\']', txt, re.I))
    m = meta("citation_title") or meta("og:title") or meta("dc.title")
    title = html.unescape(m.group(1)) if m else ""
    if not title:
        t = re.search(r"<title[^>]*>(.*?)</title>", txt, re.I | re.S)
        title = html.unescape(" ".join(t.group(1).split())) if t else ""
    dm = meta("citation_publication_date") or meta("citation_date") or meta("dc.date") or meta("article:published_time")
    au = re.findall(r'<meta[^>]+name=["\']citation_author["\'][^>]+content=["\']([^"\']+)', txt, re.I)
    doi = meta("citation_doi")
    rec = Record(uid="web:" + f.sha256[:12], title=title, kind="web", year=year_of(dm.group(1)) if dm else None,
                 provenance=run.prov(f, "web"), creators=[html.unescape(a) for a in au][:8],
                 date=dm.group(1) if dm else "", url=url, identifiers={"doi": doi.group(1)} if doi else {},
                 snippet=f"added by {by}")
    ok = run.add_record(rec)
    # merge into the saved run and re-run the directives + checks over everything
    from .core import Provenance
    for r in data["records"]:
        p = Provenance(**r.pop("provenance"))
        run.records[r["uid"]] = Record(provenance=p, **r)
    run.leads, run.rejected = data.get("leads", []), data.get("rejected", []) + run.rejected
    finish(run, data.get("queries") or [data["query"]], verify_n=10)
    return ok, run


def report(data: dict) -> str:
    recs = data["records"]
    early = [r for r in recs if r["scores"].get("earliest_in_work")]
    mentions = [r for r in early if not r["scores"].get("on_topic")]
    early = [r for r in early if r["scores"].get("on_topic")]
    early.sort(key=lambda r: (r["year"] is None, r["year"] or 0))
    L = [f"# Source Hunt report: {data['query']}", "",
         f"Run `{data['id']}` · started {data['started']} · queries: {', '.join(data.get('queries') or [data['query']])}",
         f"Sources asked: {', '.join(data['params'].get('sources', []))}", "",
         "**Directives:** oldest first · obscure first · never fabricate (every item below was returned by a public API; "
         "its raw response is saved in `raw/` and its request URL is listed so anyone can repeat it).", "",
         f"**Found:** {len(recs)} records, {len(early)} distinct works. Grades of the works: "
         + ", ".join(f"{k} {v}" for k, v in sorted((data.get('grades') or {}).items())), ""]
    L += ["## Oldest first: the earliest version of each on-topic work", "",
          f"({len(mentions)} more works only mention the topic in their full text; see run.json or the console with 'on-topic only' off.)", "", "| Year | Title | Kind | Found by | Grade |", "|---|---|---|---|---|"]
    for r in early[:60]:
        L.append(f"| {r['year'] or '?'} | [{r['title'][:110].replace('|', '/')}]({r['url']}) | {r['kind']} | "
                 f"{', '.join(r['found_by'])} | {r['grade']} |")
    rare = sorted([r for r in early if r["scores"].get("on_topic")], key=lambda r: -r["scores"].get("obscurity", 0))[:20]
    L += ["", "## Obscure first: rarely seen, rarely cited", "",
          "Score 0-100 = 45% rarely cited/used + 20% few independent sources + 20% grey or non-text + 15% not English.", "",
          "| Score | Year | Title | Why |", "|---|---|---|---|"]
    for r in rare:
        parts = ", ".join(f"{k} {v}" for k, v in r["scores"].get("obscurity_parts", {}).items() if v)
        L.append(f"| {r['scores'].get('obscurity')} | {r['year'] or '?'} | [{r['title'][:100].replace('|', '/')}]({r['url']}) | {parts} |")
    flagged = [r for r in early if r["grade"] == "flagged"]
    L += ["", "## Verification ledger", ""]
    if flagged:
        L.append("**Flagged (do not rely on these without checking):**")
        for r in flagged:
            L.append(f"- {r['title'][:120]} ({r['year']}): {r['scores'].get('grade_reason', '')}")
        L.append("")
    L.append("Grades: verified = independent registry/library + 2+ independent source families; corroborated = 2+ "
             "families; registered = registry/library only; single-source = only its own source (still a real, saved response).")
    if data.get("leads"):
        L += ["", "## Leads (unverified pointers, NOT sources)", ""] + [f"- {x['text'][:200]} (by {x['by']})" for x in data["leads"]]
    if data.get("rejected"):
        L += ["", f"## Rejected by the never-fabricate gate: {len(data['rejected'])}", ""] + \
             [f"- {x['uid']}: {x['reason']}" for x in data["rejected"][:20]]
    L += ["", "## Re-check it yourself", "",
          f"- `python3 -I scripts/sourcehunt.py audit {data['id']}` re-hashes every saved response and re-finds every record in it.",
          "- Every record in `run.json` carries `provenance.request_url`: open it to see the source's own answer.",
          "- Each check in `checks[]` carries a `recheck` URL (doi.org, Crossref, HathiTrust, Wayback)."]
    return "\n".join(L) + "\n"
