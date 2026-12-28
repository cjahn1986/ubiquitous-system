"""Watches: saved hunts that re-run and report what changed since last time.

A watch remembers a hunt's settings. `watch run` hunts again and diffs the new run against the
watch's previous run, work by work:
- new works (no identifier or title key seen before),
- works that dropped out (sources change their indexes; a disappearance is worth a look),
- whether the EARLIEST known year moved back (directive 1: the news that matters most),
- new rare finds (obscurity >= 60).

Watches live in research/watches.json (private, git-ignored like all of research/). Run them on a
schedule from your own machine, e.g. weekly with cron:
    0 7 * * 1  cd /path/to/repo && python3 -I scripts/sourcehunt.py watch run --all --quiet
"""
from __future__ import annotations

import json
import os
import re

from .core import load_run, norm, now_iso

ID_KEYS = ("doi", "ia", "oclc", "isbn", "pmid", "arxiv", "osti", "openalex", "europeana", "ntrs", "commons", "wikisource")


def path(repo_research: str) -> str:
    return os.path.join(repo_research, "watches.json")


def load(repo_research: str) -> dict:
    p = path(repo_research)
    if not os.path.exists(p):
        return {"watches": {}}
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def save(repo_research: str, data: dict):
    os.makedirs(repo_research, exist_ok=True)
    tmp = path(repo_research) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path(repo_research))


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(name))[:60].strip("-") or "watch"


def work_keys(records: list[dict]) -> dict[str, set]:
    """cluster -> set of identity keys (identifiers + a normalized-title key)."""
    out: dict[str, set] = {}
    for r in records:
        ks = out.setdefault(r.get("cluster") or r["uid"], set())
        for k in ID_KEYS:
            v = (r.get("identifiers") or {}).get(k)
            if v:
                ks.add(f"{k}:{str(v).lower()}")
        t = " ".join(norm(r.get("title", "")).split()[:10])
        if len(t) > 12:
            ks.add("t:" + t)
    return out


def diff(old: dict, new: dict) -> dict:
    """Compare two saved runs (run.json dicts) work by work."""
    ok, nk = work_keys(old["records"]), work_keys(new["records"])
    old_all = set().union(*ok.values()) if ok else set()
    new_all = set().union(*nk.values()) if nk else set()
    head = {}
    for r in new["records"]:
        c = r.get("cluster") or r["uid"]
        if r["scores"].get("earliest_in_work") or c not in head:
            head[c] = r
    old_head = {}
    for r in old["records"]:
        c = r.get("cluster") or r["uid"]
        if r["scores"].get("earliest_in_work") or c not in old_head:
            old_head[c] = r
    new_works = [head[c] for c, ks in nk.items() if c in head and not (ks & old_all)]
    gone = [old_head[c] for c, ks in ok.items() if c in old_head and not (ks & new_all)]

    def earliest(d, heads):
        ys = [r["year"] for r in heads.values() if r.get("year") and r["scores"].get("on_topic", True)]
        return min(ys) if ys else None
    e_old, e_new = earliest(old, old_head), earliest(new, head)
    pick = lambda r: {"uid": r["uid"], "year": r.get("year"), "title": r["title"][:200], "kind": r.get("kind"),
                      "url": r.get("url"), "obscurity": r["scores"].get("obscurity"), "on_topic": r["scores"].get("on_topic")}
    new_works.sort(key=lambda r: (r.get("year") is None, r.get("year") or 0))
    return {"old_run": old["id"], "new_run": new["id"], "at": now_iso(),
            "works_before": len(ok), "works_now": len(nk),
            "new": [pick(r) for r in new_works], "gone": [pick(r) for r in gone],
            "earliest_before": e_old, "earliest_now": e_new,
            "earlier_found": bool(e_old and e_new and e_new < e_old),
            "new_rare": [pick(r) for r in new_works if (r["scores"].get("obscurity") or 0) >= 60]}


def diff_md(name: str, d: dict) -> str:
    L = [f"# Watch '{name}': what changed", "", f"Previous run `{d['old_run']}` → new run `{d['new_run']}` ({d['at']})", "",
         f"Works: {d['works_before']} → {d['works_now']} · new {len(d['new'])} · dropped out {len(d['gone'])}", ""]
    if d["earlier_found"]:
        L += [f"**The earliest known year moved back: {d['earliest_before']} → {d['earliest_now']}.** "
              "Check the new oldest item's date against its scan or imprint before relying on it.", ""]
    else:
        L += [f"Earliest on-topic year: {d['earliest_before']} → {d['earliest_now']}", ""]
    for title, rows in (("New works (oldest first)", d["new"]), ("New rare finds", d["new_rare"]), ("Dropped out", d["gone"])):
        L += [f"## {title}", ""]
        if not rows:
            L += ["(none)", ""]
            continue
        for r in rows[:80]:
            L.append(f"- {r['year'] or '?'} · [{r['title'][:120]}]({r['url'] or ''}) · {r['kind']} · rare {r['obscurity']}"
                     + ("" if r.get("on_topic", True) else " · full-text mention"))
        L.append("")
    return "\n".join(L)


def previous_run(runs_root: str, w: dict) -> dict | None:
    for h in reversed(w.get("history") or []):
        p = os.path.join(runs_root, h["run"], "run.json")
        if os.path.exists(p):
            return load_run(p)
    return None
