"""Send hunted sources into Synoptic (the evidence vault in synoptic/), where claims get anchored
to verbatim quotes on a page.

For each chosen record this writes a SOURCE CARD: a plain-text file holding the catalogue record
exactly as the source returned it (title, creators, date, identifiers, the summary/abstract), its
provenance (request URL, retrieval time, response sha256, run id) and its verification checks.
With --download, the record's open full-text file (PDF or text) is fetched too: through the run's
ledger, so it is saved by sha256 like every other response.

Both go into Synoptic only through its own gateway (`syn add`, then `syn doc set` for the DOI),
never by touching its database. A quote anchored to a card supports "the catalogue says X"; a
quote anchored to the downloaded file supports "the work says X". The card says which it is.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

from .core import FetchError, Record, Run, now_iso, reopen, write_bytes

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SYNOPTIC = os.path.join(REPO, "synoptic")
MAX_DOWNLOAD = 60 * 1024 * 1024


def syn_cmd() -> list[str]:
    """The `syn` gateway: the installed command if there is one, else the package from this repo."""
    exe = shutil.which("syn")
    return [exe] if exe else [sys.executable, "-m", "synoptic"]


def _syn(args: list[str], actor: str) -> dict:
    env = dict(os.environ)
    if not shutil.which("syn"):
        env["PYTHONPATH"] = SYNOPTIC + os.pathsep + env.get("PYTHONPATH", "")
    p = subprocess.run(syn_cmd() + args + ["--json", "--actor", actor], capture_output=True, text=True, env=env, timeout=600)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip()[-400:] or f"syn exited {p.returncode}")
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"output": p.stdout.strip()[-400:]}


def card(run: Run, r: Record) -> str:
    p = r.provenance
    ids = "; ".join(f"{k}: {v}" for k, v in (r.identifiers or {}).items())
    L = ["SOURCE CARD (Source Hunt). This is the CATALOGUE RECORD of a work, as the source returned it,",
         "not the work itself. Quotes anchored here support 'the catalogue says ...'.", "",
         f"Title: {r.title}",
         f"Creators: {'; '.join(c for c in r.creators if c) or '(none given)'}",
         f"Year: {r.year or '(none given)'}   Date as given: {r.date or '-'}",
         f"Kind: {r.kind}   Language: {r.language or '-'}   Published in: {r.venue or '-'}",
         f"Identifiers: {ids or '-'}",
         f"Landing page: {r.url or '-'}",
         f"Open file: {r.access_url or '-'}",
         f"Found by: {', '.join(r.found_by)} (independent families: {', '.join(r.scores.get('families') or [])})",
         f"Grade: {r.grade} - {r.scores.get('grade_reason', '')}",
         f"Cited by: {r.cited_by if r.cited_by is not None else 'unknown'}   Rare score: {r.scores.get('obscurity')}", "",
         "PROVENANCE",
         f"Run: {run.id} (query: {run.query})",
         f"Request: {p.request_url}",
         f"Retrieved: {p.retrieved_at}   HTTP {p.http_status}   Response sha256: {p.response_sha256}", "",
         "CHECKS"]
    for c in r.checks or []:
        L.append(f"- {c['check']}: {c['result']} - {c['detail']}" + (f" (re-check: {c['recheck']})" if c.get("recheck") else ""))
    L += ["", "SUMMARY FROM THE SOURCE" + (" (OpenAlex abstract, rebuilt from its word index)" if p.connector == "openalex" else ""),
          r.snippet or "(the source gave no summary)", ""]
    return "\n".join(L)


def _safe(uid: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", uid)[:80]


def send(root: str, run_id: str, uids: list[str], download: bool = False, dry: bool = False, actor: str = "sourcehunt"):
    run, data = reopen(root, run_id)
    outdir = os.path.join(run.dir, "synoptic")
    os.makedirs(outdir, exist_ok=True)
    results = []
    for uid in uids:
        r = run.records.get(uid)
        if not r:
            results.append({"uid": uid, "error": "not in this run"})
            continue
        item = {"uid": uid, "title": r.title[:200], "files": [], "documents": []}
        cp = os.path.join(outdir, _safe(uid) + ".card.txt")
        with open(cp, "w", encoding="utf-8") as fh:
            fh.write(card(run, r))
        item["files"].append(cp)
        if download and r.access_url:
            try:
                f = run.fetch(r.access_url, "download", accept="application/pdf,text/plain;q=0.9,*/*;q=0.3", timeout=90)
                if len(f.body) > MAX_DOWNLOAD:
                    item["download"] = f"too large ({len(f.body) // 1024 // 1024} MB); kept in raw/ only"
                elif f.body[:5] == b"%PDF-":
                    fp = os.path.join(outdir, _safe(uid) + ".pdf")
                    write_bytes(fp, f.body)
                    item["files"].append(fp)
                    item["download"] = f"PDF saved (sha256 {f.sha256[:12]}...)"
                elif b"<html" in f.body[:2000].lower():
                    item["download"] = "the open link returned a web page, not a file (landing page or paywall); card only"
                else:
                    fp = os.path.join(outdir, _safe(uid) + ".txt")
                    write_bytes(fp, f.body)
                    item["files"].append(fp)
                    item["download"] = f"text saved (sha256 {f.sha256[:12]}...)"
            except FetchError as e:
                item["download"] = f"could not download: {e}"
        elif download:
            item["download"] = "no open file link for this record"
        if not dry:
            for fp in item["files"]:
                is_card = fp.endswith(".card.txt")
                args = ["add", fp, "--title", (("[card] " if is_card else "") + r.title)[:300]]
                if r.creators:
                    args += ["--authors", "; ".join(c for c in r.creators if c)[:500]]
                if r.year:
                    args += ["--year", str(r.year)]
                args += ["--notes", f"Source Hunt run {run.id}, record {uid}, response sha256 {r.provenance.response_sha256}"
                         + (" (catalogue card)" if is_card else " (full text)")]
                try:
                    out = _syn(args, actor)
                    rows = out if isinstance(out, list) else [out]
                    for row in rows:
                        doc = row.get("document_id")
                        item["documents"].append({"file": os.path.basename(fp), "document": doc,
                                                  "duplicate": row.get("duplicate", False)})
                        doi = (r.identifiers or {}).get("doi")
                        if doc and doi and not is_card:
                            try:
                                _syn(["doc", "set", str(doc), "--doi", doi], actor)
                            except RuntimeError:
                                pass
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                    item["error"] = f"syn add failed: {e}"
        results.append(item)
    run.keep.setdefault("sent", []).append({"at": now_iso(), "dry": dry, "items": results})
    run.save({k: data[k] for k in ("works", "grades", "finished", "queries") if k in data})
    run.close()
    return results
