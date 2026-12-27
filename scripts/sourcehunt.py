#!/usr/bin/env python3
"""sourcehunt.py - find real source material on any topic: oldest first, obscure first, never fabricated.

  python3 -I scripts/sourcehunt.py hunt "phlogiston" --also "phlogistic" --also "phlogistique" --before 1900
  python3 -I scripts/sourcehunt.py show RUN --oldest | --rare | --flagged [--json]
  python3 -I scripts/sourcehunt.py audit RUN          re-hash every saved response, re-find every record
  python3 -I scripts/sourcehunt.py add-url RUN URL    admit a page found elsewhere (its title comes from the page)
  python3 -I scripts/sourcehunt.py lead RUN "text" --by NAME [--why ...]   note an UNVERIFIED pointer (never a source)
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

    if args.cmd == "serve":
        from sourcehunt.server import serve
        serve(args.port)
        return 0


if __name__ == "__main__":
    sys.exit(main())
