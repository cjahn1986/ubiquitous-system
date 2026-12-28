#!/usr/bin/env python3
"""sourcehunt.py - find real source material on any topic: oldest first, obscure first, never fabricated.

  python3 -I scripts/sourcehunt.py hunt "phlogiston" --also "phlogistic" --also "phlogistique" --before 1900
  python3 -I scripts/sourcehunt.py show RUN --oldest | --rare | --flagged [--json]
  python3 -I scripts/sourcehunt.py audit RUN          re-hash every saved response, re-find every record
  python3 -I scripts/sourcehunt.py add-url RUN URL    admit a page found elsewhere (its title comes from the page)
  python3 -I scripts/sourcehunt.py lead RUN "text" --by NAME [--why ...]   note an UNVERIFIED pointer (never a source)
  python3 -I scripts/sourcehunt.py chain RUN START [--forward] [--depth 2]   walk citations back (and forward)
  python3 -I scripts/sourcehunt.py compare RUN A B    shared wording between two records / files / URLs
  python3 -I scripts/sourcehunt.py watch add|list|run|rm ...   saved hunts that re-run and show what's new
  python3 -I scripts/sourcehunt.py send RUN UID... [--download]   put sources into Synoptic (via `syn add`)
  python3 -I scripts/sourcehunt.py sources [--check]  list connectors (and test which are reachable)
  python3 -I scripts/sourcehunt.py runs               list saved runs
  python3 -I scripts/sourcehunt.py serve [--port 8777] the live research console at http://127.0.0.1:8777

Runs are saved in research/runs/<id>/ (run.json, events.ndjson, report.md, raw/<sha256>).
Standard library only. Design: research/README.md. Rules for agents: research/PROTOCOL.md.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sourcehunt import directives, verify  # noqa: E402
from sourcehunt.connectors import CONNECTORS, FAMILY, INFO  # noqa: E402
from sourcehunt.core import Run, load_run  # noqa: E402
from sourcehunt.hunt import RUNS, add_url, hunt  # noqa: E402


def resolve(run):
    if os.path.isdir(run):
        return os.path.abspath(run)
    p = os.path.join(RUNS, run)
    if os.path.isdir(p):
        return p
    hits = sorted(d for d in os.listdir(RUNS) if d.startswith(run)) if os.path.isdir(RUNS) else []
    if run == "latest" and os.path.isdir(RUNS):
        hits = sorted(os.listdir(RUNS))[-1:]
    if len(hits) == 1:
        return os.path.join(RUNS, hits[0])
    sys.exit(f"no single run matches {run!r} (see: sourcehunt.py runs)")


def line(r):
    g = {"verified": "V", "corroborated": "C", "registered": "R", "single-source": "s", "flagged": "!"}.get(r["grade"], "?")
    return (f"[{g}] {str(r['year'] or '????'):>4}  {r['kind']:<9} obs {r['scores'].get('obscurity', 0):>3}  "
            f"{r['title'][:90]}  <{', '.join(r['found_by'])}>  {r['url']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hunt")
    h.add_argument("query")
    h.add_argument("--also", action="append", default=[], help="another wording: old spelling, other language, synonym")
    h.add_argument("--sources", help="comma list (default: all). See: sources")
    h.add_argument("--before", type=int)
    h.add_argument("--after", type=int)
    h.add_argument("--limit", type=int, default=25, help="per source per pass (max 100)")
    h.add_argument("--verify", type=int, default=40, help="how many works get the network checks")
    h.add_argument("--oldest-only", action="store_true", help="skip the relevance pass")
    h.add_argument("--quiet", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("run")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--oldest", action="store_true")
    g.add_argument("--rare", action="store_true")
    g.add_argument("--flagged", action="store_true")
    g.add_argument("--all", action="store_true")
    s.add_argument("-n", type=int, default=30)
    s.add_argument("--mentions", action="store_true", help="include works that only mention the topic in full text")
    s.add_argument("--json", action="store_true")
    a = sub.add_parser("audit")
    a.add_argument("run")
    u = sub.add_parser("add-url")
    u.add_argument("run")
    u.add_argument("url")
    u.add_argument("--by", default="agent")
    le = sub.add_parser("lead")
    le.add_argument("run")
    le.add_argument("text")
    le.add_argument("--by", required=True)
    le.add_argument("--why", default="")
    so = sub.add_parser("sources")
    so.add_argument("--check", action="store_true")
    sub.add_parser("runs")
    c = sub.add_parser("chain", help="walk citation chains from a work (oldest references first)")
    c.add_argument("run")
    c.add_argument("start", help="record uid in the run, a DOI, an OpenAlex id (W123) or pmid:123")
    c.add_argument("--forward", action="store_true", help="also walk forward (works that cite it, oldest first)")
    c.add_argument("--no-back", action="store_true", help="do not walk backward")
    c.add_argument("--depth", type=int, default=2)
    c.add_argument("--per", type=int, default=10, help="works followed per step (the oldest)")
    c.add_argument("--verify", type=int, default=15)
    cm = sub.add_parser("compare", help="compare wording: record uids (their summaries), files, or URLs")
    cm.add_argument("run")
    cm.add_argument("a", help="uid | file path | http(s) URL")
    cm.add_argument("b")
    cm.add_argument("--json", action="store_true")
    w = sub.add_parser("watch", help="saved hunts that re-run and report what changed")
    wsub = w.add_subparsers(dest="wcmd", required=True)
    wa = wsub.add_parser("add")
    wa.add_argument("name")
    wa.add_argument("query")
    wa.add_argument("--also", action="append", default=[])
    wa.add_argument("--sources")
    wa.add_argument("--before", type=int)
    wa.add_argument("--after", type=int)
    wa.add_argument("--limit", type=int, default=25)
    wa.add_argument("--verify", type=int, default=30)
    wsub.add_parser("list")
    wr = wsub.add_parser("run")
    wr.add_argument("name", nargs="?")
    wr.add_argument("--all", action="store_true")
    wr.add_argument("--quiet", action="store_true")
    wrm = wsub.add_parser("rm")
    wrm.add_argument("name")
    se = sub.add_parser("send", help="put sources into Synoptic as cards (+ open full text with --download)")
    se.add_argument("run")
    se.add_argument("uids", nargs="+")
    se.add_argument("--download", action="store_true", help="also fetch the open full-text file (PDF/text)")
    se.add_argument("--dry-run", action="store_true", help="write the cards and files, do not call syn")
    sv = sub.add_parser("serve")
    sv.add_argument("--port", type=int, default=8777)
    args = ap.parse_args()

    if args.cmd == "hunt":
        def show(ev):
            t = ev["type"]
            if t == "connector_done":
                print(f"  {ev['connector']:<17} {ev['records']:>3} records" + (f"  ({ev['error']})" if ev["error"] else "")
                      + (f"  [{ev['rejected']} rejected]" if ev["rejected"] else "") + (f"  q={ev['query']}" if ev["query"] != args.query else ""))
            elif t == "phase":
                print(f"-- {ev['name']} --")
        run = hunt(args.query, sources=args.sources.split(",") if args.sources else None, also=args.also,
                   before=args.before, after=args.after, limit=args.limit, verify_n=args.verify,
                   relevance=not args.oldest_only, listeners=[] if args.quiet else [show])
        d = load_run(run.dir)
        print(f"\nRun {run.id}: {len(d['records'])} records, {len(d['works'])} works; grades {d['grades']}")
        print("Oldest first (on-topic works; `show RUN --mentions` adds full-text mentions):")
        for r in sorted([r for r in d["records"] if r["scores"].get("earliest_in_work") and r["scores"].get("on_topic")],
                        key=lambda r: (r["year"] is None, r["year"] or 0))[:12]:
            print("  " + line(r))
        print(f"\nReport: {os.path.relpath(os.path.join(run.dir, 'report.md'))}")
        return 0

    if args.cmd == "show":
        d = load_run(resolve(args.run))
        recs = d["records"]
        works = [r for r in recs if r["scores"].get("earliest_in_work") and (args.mentions or r["scores"].get("on_topic"))]
        if args.rare:
            sel = sorted([r for r in works if r["scores"].get("on_topic")], key=lambda r: -r["scores"].get("obscurity", 0))
        elif args.flagged:
            sel = [r for r in recs if r["grade"] == "flagged"]
        elif args.all:
            sel = sorted(recs, key=lambda r: (r["year"] is None, r["year"] or 0))
        else:
            sel = sorted(works, key=lambda r: (r["year"] is None, r["year"] or 0))
        sel = sel[: args.n]
        if args.json:
            print(json.dumps(sel, ensure_ascii=False, indent=1))
        else:
            for r in sel:
                print(line(r))
                if args.flagged:
                    print("      ", r["scores"].get("grade_reason"))
        return 0

    if args.cmd == "audit":
        ok, problems, n, m = verify.audit(resolve(args.run))
        print(f"{'OK' if ok else 'PROBLEMS'}: {n} records checked against {m} saved responses.")
        for p in problems[:50]:
            print("  -", p)
        return 0 if ok else 1

    if args.cmd == "add-url":
        d = resolve(args.run)
        try:
            ok, run = add_url(os.path.dirname(d), os.path.basename(d), args.url, by=args.by)
        except Exception as e:   # unreachable, 404, blocked: say so; nothing is admitted
            print(f"NOT ADMITTED: could not fetch the page ({e}).")
            print(f"  Record it as a lead instead:  sourcehunt.py lead {os.path.basename(d)} \"{args.url}\" --by {args.by or 'you'} --why \"page not reachable from here\"")
            return 1
        if not ok:
            print("NOT ADMITTED:", run.rejected[-1]["reason"] if run.rejected else "unknown reason")
            return 1
        print("Admitted. Re-graded the run; see show / report.md.")
        return 0

    if args.cmd == "lead":
        d = resolve(args.run)
        data = load_run(d)
        data.setdefault("leads", []).append({"text": args.text[:2000], "by": args.by, "why": args.why[:500],
                                             "status": "unverified lead"})
        json.dump(data, open(os.path.join(d, "run.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        with open(os.path.join(d, "events.ndjson"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "lead", "text": args.text[:300], "by": args.by}) + "\n")
        print("Lead noted. It is NOT a source until a connector or add-url finds it.")
        return 0

    if args.cmd == "sources":
        import tempfile
        tmp = tempfile.mkdtemp(prefix="sh-check-")
        for k, (name, about, era) in INFO.items():
            st = ""
            if args.check:
                r = Run(tmp, "check", run_id="check")
                try:
                    n = len(CONNECTORS[k](r, "water", {"limit": 1, "relevance": False}))
                    st = f"reachable ({n})"
                except Exception as e:
                    st = f"UNREACHABLE: {str(e)[:60]}"
            print(f"{k:<17} {name:<18} {era:<14} family={FAMILY[k]:<12} {about}" + (f"\n{'':<17} -> {st}" if st else ""))
        return 0

    if args.cmd == "runs":
        if not os.path.isdir(RUNS):
            print("no runs yet")
            return 0
        for rid in sorted(os.listdir(RUNS)):
            p = os.path.join(RUNS, rid, "run.json")
            if os.path.exists(p):
                d = load_run(p)
                print(f"{rid}  {len(d['records']):>4} records  {d.get('grades', {})}  {d['query']}")
        return 0

    if args.cmd == "chain":
        from sourcehunt.chain import walk
        d = resolve(args.run)
        run, summ = walk(os.path.dirname(d), os.path.basename(d), args.start, back=not args.no_back,
                         forward=args.forward, depth=args.depth, per=args.per, verify_n=args.verify)
        if not summ["seed"]:
            print(f"Could not resolve {args.start!r} to a work. Give a DOI, an OpenAlex id (W...), pmid:N, or a uid from the run.")
            return 1
        print(f"Walked from {summ['seed']}: {len(run.edges)} citation links in this run.")
        for b in summ["branches"]:
            print(f"  {b['direction']:<7} depth {b['depth']}  from {b['from']} ({b['from_year'] or '?'}): {b['found']} kept - {b['note']}")
        print("Oldest works reached (no further references found in the index):")
        for a in summ["oldest_ancestors"][:12]:
            print(f"  {a['year'] or '????'}  {a['title'][:100]}  [{a['uid']}]")
        print("A chain that stops is where the index runs out, not where the idea began: older works cite in prose and "
              "footnotes. Continue with the origin-tracer.")
        return 0

    if args.cmd == "compare":
        from sourcehunt import reuse
        from sourcehunt.core import reopen
        d = resolve(args.run)
        run, data = reopen(os.path.dirname(d), os.path.basename(d))
        texts = []
        for x in (args.a, args.b):
            if x in run.records:
                r = run.records[x]
                texts.append((f"{x} ({r.year or '?'}) {r.title[:80]}", r.snippet or "", r.year))
            elif x.startswith(("http://", "https://")):
                f = run.fetch(x, "compare", accept="text/html,text/plain;q=0.9,*/*;q=0.5")
                txt = f.text()
                texts.append((f"{x} (saved raw/{f.sha256[:12]})", reuse.html_text(txt) if "<" in txt[:2000] else txt, None))
            elif os.path.isfile(x):
                texts.append((x, open(x, encoding="utf-8", errors="replace").read(), None))
            else:
                sys.exit(f"{x!r} is not a uid in this run, a URL, or a file")
        res = reuse.compare(texts[0][1], texts[1][1])
        res.update(a=texts[0][0], b=texts[1][0])
        ya, yb = texts[0][2], texts[1][2]
        res["earlier"] = ("A" if ya and yb and ya < yb else "B" if ya and yb and yb < ya else "unknown")
        run.keep.setdefault("comparisons", []).append(res)
        run.save({k: data[k] for k in ("works", "grades", "finished", "queries") if k in data})
        run.close()
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
            return 0
        print(f"A: {res['a']}  ({res['words_a']} words)\nB: {res['b']}  ({res['words_b']} words)")
        print(f"Shared 5-word runs: {res['shared']} · {int(res['a_in_b'] * 100)}% of A is in B · "
              f"{int(res['b_in_a'] * 100)}% of B is in A · Jaccard {res['jaccard']}")
        print(f"Verdict: {res['verdict']}" + (f" · earlier text: {res['earlier']}" if res["earlier"] != "unknown" else ""))
        for p in res["passages"]:
            print(f"  \u201c{p[:300]}\u201d")
        if res["shared"] and res["earlier"] != "unknown":
            print("The earlier text is a candidate source, not proof: both may copy a third, older text.")
        return 0

    if args.cmd == "watch":
        return watch_cmd(args)

    if args.cmd == "send":
        from sourcehunt.synoptic_bridge import send
        d = resolve(args.run)
        res = send(os.path.dirname(d), os.path.basename(d), args.uids, download=args.download, dry=args.dry_run)
        for it in res:
            if it.get("error") and not it.get("files"):
                print(f"! {it['uid']}: {it['error']}")
                continue
            docs = ", ".join(f"doc {x['document']}" + (" (already there)" if x["duplicate"] else "") for x in it["documents"])
            print(f"+ {it['uid']}: {it['title'][:80]}")
            print(f"    files: {', '.join(os.path.basename(f) for f in it['files'])}" + (f" · {it['download']}" if it.get("download") else ""))
            if docs:
                print(f"    Synoptic: {docs}")
            if it.get("error"):
                print(f"    ! {it['error']}")
        if args.dry_run:
            print(f"Dry run: cards and files are in {os.path.join(d, 'synoptic')}; nothing was sent to Synoptic.")
        return 0

    if args.cmd == "serve":
        from sourcehunt.server import serve
        serve(args.port)
        return 0


def watch_cmd(args):
    from sourcehunt import watch as W
    research = os.path.dirname(RUNS)
    data = W.load(research)
    ws = data["watches"]
    if args.wcmd == "add":
        key = W.slug(args.name)
        ws[key] = {"name": args.name, "query": args.query, "also": args.also,
                   "sources": args.sources.split(",") if args.sources else None, "before": args.before,
                   "after": args.after, "limit": args.limit, "verify": args.verify,
                   "created": __import__("sourcehunt.core", fromlist=["now_iso"]).now_iso(), "history": []}
        W.save(research, data)
        print(f"Watch '{key}' saved. Run it now or on a schedule:  sourcehunt.py watch run {key}")
        return 0
    if args.wcmd == "list":
        if not ws:
            print("no watches yet (sourcehunt.py watch add NAME \"query\")")
        for k, w in ws.items():
            last = (w.get("history") or [{}])[-1]
            print(f"{k:<24} {w['query']!r:<34} runs {len(w.get('history') or [])}"
                  + (f" · last {last.get('at', '')[:10]} +{last.get('new', 0)} new" if last else ""))
        return 0
    if args.wcmd == "rm":
        ws.pop(W.slug(args.name), None)
        W.save(research, data)
        print("removed")
        return 0
    names = list(ws) if args.all else [W.slug(args.name or "")]
    for k in names:
        w = ws.get(k)
        if not w:
            print(f"no watch named {k!r}")
            continue
        prev = W.previous_run(RUNS, w)
        run = hunt(w["query"], sources=w.get("sources"), also=w.get("also") or [], before=w.get("before"),
                   after=w.get("after"), limit=w.get("limit", 25), verify_n=w.get("verify", 30))
        new = load_run(run.dir)
        entry = {"run": run.id, "at": new.get("finished") or new.get("saved"), "works": len(new.get("works") or [])}
        if prev:
            d = W.diff(prev, new)
            md = W.diff_md(w["name"], d)
            open(os.path.join(run.dir, "watch-diff.md"), "w", encoding="utf-8").write(md)
            json.dump(d, open(os.path.join(run.dir, "watch-diff.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            entry.update(new=len(d["new"]), gone=len(d["gone"]), earlier_found=d["earlier_found"])
            print(f"[{k}] run {run.id}: {len(d['new'])} new works, {len(d['gone'])} dropped out"
                  + (f", EARLIEST YEAR MOVED BACK {d['earliest_before']} -> {d['earliest_now']}" if d["earlier_found"] else "")
                  + f". Details: {os.path.join(run.dir, 'watch-diff.md')}")
            if not args.quiet:
                for r in d["new"][:10]:
                    print(f"   + {r['year'] or '????'}  {r['title'][:100]}")
        else:
            entry.update(new=None)
            print(f"[{k}] first run {run.id}: baseline saved; the next run will show what changed.")
        w.setdefault("history", []).append(entry)
        W.save(research, data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
