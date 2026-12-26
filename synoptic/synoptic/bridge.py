"""Bridge to the Ubiquitous System's pattern engine (BRIEF.md section 12). Read-only.

Exports the library's structure as graphs (entities, claims, sources) in formats the repo's
`scripts/patterns.py`, networkx, Gephi and yEd read, builds `scripts/analogy.py` input, and
runs those scripts with honest cautions about small samples.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from . import gateway

GRAPH_KINDS = ("entities", "claims", "sources")
FORMATS = ("edgelist", "json", "graphml")
SMALL_GRAPH = 30
SMALL_SAMPLE = 50
STOP = {"that", "this", "with", "from", "were", "was", "have", "been", "only", "into", "than", "then", "they",
        "their", "there", "which", "would", "could", "about", "some", "more", "most", "also", "does", "gave",
        "give", "used", "uses", "using", "very", "such", "these", "those", "what", "when", "where", "while"}


class BridgeError(RuntimeError):
    """A pattern-engine script failed."""


class BridgeUnavailable(BridgeError):
    """A script or a package it needs is missing (reported as SKIP by `syn check`)."""


@dataclass
class Graph:
    of: str
    scope: str
    nodes: dict = field(default_factory=dict)   # token -> attrs (label, type, ...)
    edges: dict = field(default_factory=dict)   # (u, v) with u < v -> attrs (weight, stances...)

    @property
    def isolated(self) -> list[str]:
        linked = {n for e in self.edges for n in e}
        return [n for n in self.nodes if n not in linked]

    def degrees(self) -> dict[str, int]:
        d = Counter()
        for u, v in self.edges:
            d[u] += 1
            d[v] += 1
        return {n: d.get(n, 0) for n in self.nodes}


# ------------------------------------------------------------------ scope

def _scope_claims(conn: sqlite3.Connection, question: int | None) -> list[sqlite3.Row]:
    if question is not None:
        if not conn.execute("SELECT 1 FROM questions WHERE id = ?", (question,)).fetchone():
            raise gateway.GatewayError(f"no question {question}")
        return conn.execute("""SELECT c.* FROM claims c JOIN question_claims qc ON qc.claim_id = c.id
                               WHERE qc.question_id = ? AND qc.status = 'included' ORDER BY c.id""",
                            (question,)).fetchall()
    return conn.execute("SELECT * FROM claims WHERE status = 'active' ORDER BY id").fetchall()


def _scope_label(question: int | None) -> str:
    return f"question {question}" if question is not None else "whole library (active claims)"


def _num(token: str) -> tuple[str, int]:
    """'E12' -> ('E', 12), so E2 sorts before E10."""
    return token[0], int(token[1:])


def _key(u: str, v: str) -> tuple[str, str]:
    return (u, v) if _num(u) < _num(v) else (v, u)


def _sorted_edges(g: "Graph"):
    return sorted(g.edges.items(), key=lambda kv: (_num(kv[0][0]), _num(kv[0][1])))


# ------------------------------------------------------------------ graphs

def build_graph(conn: sqlite3.Connection, of: str = "entities", question: int | None = None) -> Graph:
    if of not in GRAPH_KINDS:
        raise gateway.GatewayError(f"graph must be one of {', '.join(GRAPH_KINDS)}")
    claims = _scope_claims(conn, question)
    ids = [c["id"] for c in claims]
    g = Graph(of, _scope_label(question))
    if of == "entities":
        by_claim = defaultdict(set)
        for cid in ids:
            for r in conn.execute("SELECT entity_id FROM claim_entities WHERE claim_id = ?", (cid,)):
                by_claim[cid].add(r[0])
        counts = Counter(e for s in by_claim.values() for e in s)
        for eid in counts:
            e = conn.execute("SELECT name, type FROM entities WHERE id = ?", (eid,)).fetchone()
            g.nodes[f"E{eid}"] = {"label": e["name"], "type": e["type"], "claims": counts[eid]}
        for cid, ents in by_claim.items():
            for a, b in combinations(sorted(ents), 2):
                k = _key(f"E{a}", f"E{b}")
                g.edges.setdefault(k, {"weight": 0, "claims": []})
                g.edges[k]["weight"] += 1
                g.edges[k]["claims"].append(cid)
    elif of == "claims":
        for c in claims:
            g.nodes[f"C{c['id']}"] = {"label": f"#{c['id']} {c['statement'][:60]}", "type": c["kind"],
                                      "grade": c["grade"], "document": c["document_id"]}
        if ids:
            marks = ",".join("?" * len(ids))
            for l in conn.execute(f"SELECT * FROM claim_links WHERE from_claim IN ({marks}) AND to_claim IN ({marks})",
                                  ids + ids):
                k = _key(f"C{l['from_claim']}", f"C{l['to_claim']}")
                e = g.edges.setdefault(k, {"weight": 0, "stances": []})
                e["weight"] += 1
                e["stances"].append(l["stance"])
    else:  # sources
        doc_of = {c["id"]: c["document_id"] for c in claims}
        for d in sorted(set(doc_of.values())):
            r = conn.execute("SELECT title, year, kind FROM documents WHERE id = ?", (d,)).fetchone()
            g.nodes[f"D{d}"] = {"label": r["title"], "type": r["kind"], "year": r["year"],
                                "claims": sum(1 for x in doc_of.values() if x == d)}
        if ids:
            marks = ",".join("?" * len(ids))
            for l in conn.execute(f"SELECT * FROM claim_links WHERE from_claim IN ({marks}) AND to_claim IN ({marks})",
                                  ids + ids):
                a, b = doc_of[l["from_claim"]], doc_of[l["to_claim"]]
                if a == b:
                    continue
                k = _key(f"D{a}", f"D{b}")
                e = g.edges.setdefault(k, {"weight": 0, "supports": 0, "contradicts": 0, "qualifies": 0,
                                           "duplicates": 0})
                e["weight"] += 1
                e[l["stance"]] += 1
    return g


# ----------------------------------------------------------------- formats

def to_edgelist(g: Graph) -> str:
    lines = [f"# Synoptic {g.of} graph — {g.scope}: {len(g.nodes)} nodes, {len(g.edges)} edges"
             + (f", {len(g.isolated)} isolated (not listed below)" if g.isolated else ""),
             "# Format: one 'u v weight' edge per line; read by: python3 scripts/patterns.py network FILE",
             "# Legend:"]
    for n in sorted(g.nodes, key=_num):
        a = g.nodes[n]
        lines.append(f"# {n} = {' '.join(str(a['label']).split())} ({a['type']})")
    for (u, v), a in _sorted_edges(g):
        lines.append(f"{u} {v} {a['weight']}")
    return "\n".join(lines) + "\n"


def to_json(g: Graph) -> str:
    """networkx node-link data (also usable by d3)."""
    data = {"directed": False, "multigraph": False, "graph": {"of": g.of, "scope": g.scope, "generator": "Synoptic"},
            "nodes": [{"id": n, **g.nodes[n]} for n in sorted(g.nodes, key=_num)],
            "links": [{"source": u, "target": v, **a} for (u, v), a in _sorted_edges(g)]}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def to_graphml(g: Graph) -> str:
    keys = [("label", "node", "string"), ("type", "node", "string"), ("weight", "edge", "double"),
            ("stances", "edge", "string")]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">']
    out += [f'  <key id="{k}" for="{f}" attr.name="{k}" attr.type="{t}"/>' for k, f, t in keys]
    out.append(f'  <graph id="synoptic-{g.of}" edgedefault="undirected">')
    for n in sorted(g.nodes, key=_num):
        a = g.nodes[n]
        out.append(f'    <node id="{n}"><data key="label">{xml_escape(str(a["label"]))}</data>'
                   f'<data key="type">{xml_escape(str(a["type"]))}</data></node>')
    for i, ((u, v), a) in enumerate(_sorted_edges(g)):
        st = ",".join(a.get("stances", [])) or ",".join(s for s in ("supports", "contradicts", "qualifies",
                                                                    "duplicates") if a.get(s))
        out.append(f'    <edge id="e{i}" source="{u}" target="{v}"><data key="weight">{a["weight"]}</data>'
                   + (f'<data key="stances">{xml_escape(st)}</data>' if st else "") + "</edge>")
    out += ["  </graph>", "</graphml>"]
    return "\n".join(out) + "\n"


def render(g: Graph, fmt: str) -> str:
    if fmt not in FORMATS:
        raise gateway.GatewayError(f"format must be one of {', '.join(FORMATS)}")
    return {"edgelist": to_edgelist, "json": to_json, "graphml": to_graphml}[fmt](g)


# ----------------------------------------------------------------- analogy

def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 3 and w not in STOP}


def resolve_entity(conn: sqlite3.Connection, ref: str) -> sqlite3.Row:
    if str(ref).isdigit():
        row = conn.execute("SELECT * FROM entities WHERE id = ?", (int(ref),)).fetchone()
    else:
        row = gateway.find_entity(conn, str(ref))
    if row is None:
        raise gateway.GatewayError(f"no entity {ref!r}")
    return row


def analogy_spec(conn: sqlite3.Connection, entity: str, *, question: int | None = None, prop: str | None = None,
                 include_neighbours: bool = False) -> dict:
    """Input for scripts/analogy.py, built from the library with clearly labelled local proxies."""
    x = resolve_entity(conn, entity)
    claims = _scope_claims(conn, question)
    by_entity: dict[int, list] = defaultdict(list)
    for c in claims:
        for r in conn.execute("SELECT entity_id FROM claim_entities WHERE claim_id = ?", (c["id"],)):
            by_entity[r[0]].append(c)
    mine = by_entity.get(x["id"], [])
    if not mine:
        raise gateway.GatewayError(f"entity {x['name']!r} has no claims in {_scope_label(question)}")
    neighbours = {e for e, cl in by_entity.items() if e != x["id"] and {c["id"] for c in cl} & {c["id"] for c in mine}}
    if not prop:
        asserted = [c["statement"] for c in mine if c["kind"] == "assertion"] or [c["statement"] for c in mine]
        prop = "; ".join(asserted[:2])[:240]
    my_tokens = _tokens(" ".join(c["statement"] for c in mine))
    cands = []
    for eid, cl in by_entity.items():
        if eid == x["id"] or (eid in neighbours and not include_neighbours):
            continue
        e = conn.execute("SELECT name, type FROM entities WHERE id = ?", (eid,)).fetchone()
        theirs = _tokens(" ".join(c["statement"] for c in cl))
        overlap = len(my_tokens & theirs) / max(1, len(my_tokens | theirs))
        cands.append({"name": e["name"], "oa_score": round(overlap, 3), "oa_level": 3 if e["type"] != x["type"] else 1,
                      "sources": len({c["document_id"] for c in cl}), "type": e["type"],
                      "shared_words": sorted(my_tokens & theirs)[:8], "neighbour": eid in neighbours})
    return {"concept": x["name"], "prop": prop, "candidates": sorted(cands, key=lambda c: -c["oa_score"]),
            "_synoptic": {
                "scope": _scope_label(question), "entity_id": x["id"], "excluded_neighbours": len(neighbours),
                "proxies": "oa_score = word overlap (Jaccard) between the two entities' claim statements, NOT an "
                           "OpenAlex score; oa_level = 3 if the entity types differ else 1; sources = documents "
                           "with claims about the candidate. A high score means 'worth testing first', never 'true'."}}


# ----------------------------------------------------------------- scripts

def scripts_dir() -> Path:
    env = os.environ.get("SYNOPTIC_SCRIPTS")
    return Path(env).expanduser().resolve() if env else Path(__file__).resolve().parents[2] / "scripts"


def _script(name: str) -> Path:
    p = scripts_dir() / name
    if not p.exists():
        raise BridgeUnavailable(f"{name} not found in {scripts_dir()} (set SYNOPTIC_SCRIPTS to the Ubiquitous "
                                "System's scripts/ folder)")
    return p


def run_script(name: str, args: list[str], timeout: int = 300) -> str:
    try:
        proc = subprocess.run([sys.executable, str(_script(name)), *args], capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        raise BridgeError(f"{name} took longer than {timeout}s and was stopped") from None
    if proc.returncode != 0:
        err = proc.stderr.strip()
        missing = re.search(r"No module named '([\w.]+)'", err)
        if missing:
            raise BridgeUnavailable(f"{name} needs the Python package '{missing.group(1)}': "
                                    "pip install numpy scipy networkx")
        raise BridgeError(f"{name} failed: {err.splitlines()[-1] if err else proc.returncode}")
    return proc.stdout


def run_patterns(conn: sqlite3.Connection, command: str, *, of: str = "entities",
                 question: int | None = None) -> str:
    """Run scripts/patterns.py network|powerlaw on the library graph, with small-sample cautions."""
    if command not in ("network", "powerlaw"):
        raise gateway.GatewayError("patterns command must be network or powerlaw")
    g = build_graph(conn, of, question)
    head = [f"Synoptic {of} graph — {g.scope}: {len(g.nodes)} nodes, {len(g.edges)} edges"]
    if not g.edges:
        return "\n".join(head + ["Nothing to test: the graph has no edges yet (link claims or add entities)."])
    with tempfile.TemporaryDirectory(prefix="syn-patterns-") as tmp:
        path = Path(tmp) / "data.txt"
        if command == "network":
            path.write_text(to_edgelist(g), encoding="utf-8")
            n, limit = len({x for e in g.edges for x in e}), SMALL_GRAPH
            what = "nodes; the random-graph null is weak at this size"
        else:
            degs = [d for d in g.degrees().values() if d > 0]
            path.write_text("\n".join(map(str, degs)) + "\n", encoding="utf-8")
            n, limit = len(degs), SMALL_SAMPLE
            what = "degree values; power-law fits need hundreds of points"
        out = run_script("patterns.py", [command, str(path)])
    if n < limit:
        head.append(f"CAUTION: only {n} {what}. Treat the verdict below as a sketch, not a finding.")
    return "\n".join(head) + "\n\n" + out.rstrip() + "\n"


def run_analogy(spec: dict) -> str:
    with tempfile.TemporaryDirectory(prefix="syn-analogy-") as tmp:
        path = Path(tmp) / "spec.json"
        path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        out = run_script("analogy.py", [str(path)])
    info = spec["_synoptic"]
    note = (f"\nSynoptic: candidates are entities in {info['scope']} that never share a claim with "
            f"'{spec['concept']}' ({info['excluded_neighbours']} neighbour(s) left out).\n"
            f"Proxies: {info['proxies']}\n"
            "To keep one, record it as a hypothesis: syn note \"…\" --title \"…\", then syn claim add --kind hypothesis.\n")
    return out.rstrip() + "\n" + note
