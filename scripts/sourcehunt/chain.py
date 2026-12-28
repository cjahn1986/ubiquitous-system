"""Citation chains: walk BACK through reference lists toward where an idea entered the literature,
and FORWARD to what came after. Directive 1 (oldest first) is applied at every step: the oldest
references are followed first.

Every work found on the way is admitted through the same never-fabricate gate as a hunt (it must
be inside a response this program fetched and saved). Each link is stored as an edge
{from: citing uid, to: cited uid, via, rel: "cites"} in run.json, so the console and the agents can
draw the lineage.

Sources: OpenAlex reference lists (referenced_works) and "cites:" filter; Europe PMC reference and
citation lists for PubMed records. Old works often have NO reference list in any index (pre-1900
citation was in footnotes and prose), so a chain that stops is a finding, not a failure: the
report says where each branch ran out, and the origin-tracer continues by reading.
"""
from __future__ import annotations

import hashlib
import urllib.parse

from .connectors import OA_SELECT, oa_record
from .core import FetchError, Record, Run, reopen, year_of

enc = urllib.parse.quote
OA = "https://api.openalex.org"


def _oa_id(rec: Record) -> str:
    return (rec.identifiers or {}).get("openalex", "")


def resolve_seed(run: Run, start: str) -> Record | None:
    """A uid in the run, a DOI (10.x/...), an OpenAlex id (W123) or a PMID ("pmid:123")."""
    if start in run.records:
        rec = run.records[start]
        if _oa_id(rec) or (rec.identifiers or {}).get("pmid"):
            return rec
        doi = (rec.identifiers or {}).get("doi")
        if doi:
            got = _oa_lookup(run, "doi:" + doi)
            if got:
                return got
        return rec
    s = start.strip()
    if s.lower().startswith("https://doi.org/"):
        s = s[16:]
    if s.startswith("10."):
        return _oa_lookup(run, "doi:" + s)
    if s[:1] in "Ww" and s[1:].isdigit():
        return _oa_lookup(run, s.upper())
    if s.lower().startswith("pmid:"):
        return _oa_lookup(run, "pmid:" + s[5:])
    return None


def _oa_lookup(run: Run, key: str) -> Record | None:
    try:
        f = run.fetch(f"{OA}/works/{enc(key, safe=':')}?select={OA_SELECT}", "openalex")
    except FetchError as e:
        run.emit("chain_note", note=f"OpenAlex has no work for {key}: {e}")
        return None
    return run.add_record(oa_record(run, f, f.json()))


def _oa_batch(run: Run, ids: list[str]) -> list[Record]:
    out = []
    for i in range(0, len(ids), 50):
        part = ids[i:i + 50]
        url = (f"{OA}/works?filter=openalex_id:{'|'.join(part)}&per-page=50&select={OA_SELECT}"
               "&sort=publication_year:asc")
        f = run.fetch(url, "openalex")
        out += [oa_record(run, f, w) for w in f.json().get("results", [])]
    return out


def _edge(run: Run, citing: str, cited: str, via: str):
    e = {"from": citing, "to": cited, "via": via, "rel": "cites"}
    if e not in run.edges:
        run.edges.append(e)
        run.emit("edge", **e)


def back_openalex(run: Run, rec: Record, per: int) -> tuple[list[Record], str]:
    wid = _oa_id(rec)
    f = run.fetch(f"{OA}/works/{wid}?select=id,referenced_works,publication_year", "openalex")
    refs = [str(x).rsplit("/", 1)[-1] for x in (f.json().get("referenced_works") or [])]
    if not refs:
        return [], "no reference list in OpenAlex"
    got = []
    for r in _oa_batch(run, refs[:200]):          # up to 200 references; kept oldest first
        r = run.add_record(r)
        if r:
            _edge(run, rec.uid, r.uid, "openalex")
            got.append(r)
    got.sort(key=lambda r: (r.year is None, r.year or 0))
    note = f"{len(refs)} references" + (" (first 200 fetched)" if len(refs) > 200 else "")
    return got[:per], note


def forward_openalex(run: Run, rec: Record, per: int) -> tuple[list[Record], str]:
    wid = _oa_id(rec)
    url = f"{OA}/works?filter=cites:{wid}&per-page={per}&select={OA_SELECT}&sort=publication_year:asc"
    f = run.fetch(url, "openalex")
    j = f.json()
    got = []
    for w in j.get("results", []):
        r = run.add_record(oa_record(run, f, w))
        if r:
            _edge(run, r.uid, rec.uid, "openalex")
            got.append(r)
    return got, f"{(j.get('meta') or {}).get('count', len(got))} citing works (oldest {len(got)} fetched)"


def _epmc_ref_record(run: Run, f, w: dict) -> Record:
    src, wid = w.get("source", "MED"), w.get("id", "")
    fallback = hashlib.sha1(str(w.get("title", "")).encode("utf-8")).hexdigest()[:12]   # stable across runs
    return Record(uid=f"europepmc:{src}:{wid}" if wid else f"europepmc:ref:{fallback}",
                  title=w.get("title") or "", kind="article", year=year_of(w.get("pubYear")),
                  provenance=run.prov(f, "europepmc"), creators=[w.get("authorString", "")][:1],
                  venue=w.get("journalAbbreviation") or w.get("journalTitle") or "",
                  url=f"https://europepmc.org/article/{src}/{wid}" if wid else "",
                  identifiers={k: v for k, v in {"pmid": wid if src == "MED" else "", "doi": w.get("doi")}.items() if v})


def epmc(run: Run, rec: Record, per: int, direction: str) -> tuple[list[Record], str]:
    pmid = (rec.identifiers or {}).get("pmid")
    kind = "references" if direction == "back" else "citations"
    url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/MED/{pmid}/{kind}?format=json&pageSize={min(per * 4, 1000)}"
    f = run.fetch(url, "europepmc", timeout=45)
    j = f.json()
    items = ((j.get("referenceList") or {}).get("reference") if kind == "references"
             else (j.get("citationList") or {}).get("citation")) or []
    got = []
    for w in items:
        r = run.add_record(_epmc_ref_record(run, f, w))
        if r:
            _edge(run, rec.uid, r.uid, "europepmc") if direction == "back" else _edge(run, r.uid, rec.uid, "europepmc")
            got.append(r)
    got.sort(key=lambda r: (r.year is None, r.year or 0))
    return got[:per], f"{j.get('hitCount', len(items))} {kind} in Europe PMC"


def step(run: Run, rec: Record, direction: str, per: int):
    if _oa_id(rec):
        return (back_openalex if direction == "back" else forward_openalex)(run, rec, per)
    if (rec.identifiers or {}).get("pmid"):
        return epmc(run, rec, per, direction)
    return [], "no OpenAlex id or PMID: hunt its exact title or add its DOI to walk from it"


def walk(root: str, run_id: str, start: str, back: bool = True, forward: bool = False, depth: int = 2,
         per: int = 10, verify_n: int = 15, listeners=()):
    """Walk citations from `start` (uid in the run, DOI, OpenAlex W-id or pmid:N). Returns (run, summary)."""
    from .hunt import finish
    run, data = reopen(root, run_id)
    run.listeners.extend(listeners)
    run.emit("chain_start", start=start, back=back, forward=forward, depth=depth, per=per)
    seed = resolve_seed(run, start)
    summary = {"start": start, "seed": seed.uid if seed else None, "branches": [], "depth": depth}
    if not seed:
        run.emit("chain_note", note=f"could not resolve {start!r} to a work with a reference list")
    else:
        for direction, on in (("back", back), ("forward", forward)):
            if not on:
                continue
            frontier, seen = [seed], {seed.uid}
            for d in range(1, depth + 1):
                nxt = []
                for node in frontier:
                    try:
                        got, note = step(run, node, direction, per)
                    except FetchError as e:
                        got, note = [], f"fetch failed: {e}"
                    summary["branches"].append({"direction": direction, "depth": d, "from": node.uid,
                                                "from_year": node.year, "found": len(got), "note": note})
                    run.emit("chain_step", direction=direction, depth=d, node=node.uid, found=len(got), note=note)
                    for g in got:
                        if g.uid not in seen:
                            seen.add(g.uid)
                            nxt.append(g)
                # follow the OLDEST works further back (directive 1); forward: the oldest citers
                nxt.sort(key=lambda r: (r.year is None, r.year or 0))
                frontier = nxt[:per]
                if not frontier:
                    break
    # oldest ancestors reached through the back-chain, and where branches stopped
    cited = {e["to"] for e in run.edges}
    citing = {e["from"] for e in run.edges}
    ancestors = [run.records[u] for u in cited - citing if u in run.records]
    ancestors.sort(key=lambda r: (r.year is None, r.year or 0))
    summary["oldest_ancestors"] = [{"uid": r.uid, "year": r.year, "title": r.title[:200]} for r in ancestors[:15]]
    chains = run.keep.setdefault("chains", [])
    chains.append(summary)
    finish(run, data.get("queries") or [data["query"]], verify_n=verify_n)
    return run, summary
