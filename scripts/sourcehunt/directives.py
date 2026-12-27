"""The three primary directives, as code.

1. OLDEST FIRST   cluster records into works, find each work's earliest attestation, and order
                  everything from the oldest known year to the present.
2. OBSCURE FIRST  a transparent 0-100 "rarely seen" score with its parts shown, so rare,
                  rarely used and rarely cited material rises instead of sinking.
3. NEVER FABRICATE enforced in core.Run.add_record (no record without a fetched response that
                  contains it); verification lives in verify.py.
"""
from __future__ import annotations

import math

from .connectors import FAMILY
from .core import GREY, norm

STOP = set("a an and the of in on for to from by with at as is are was were be or into about over under "
           "between its their this that these those via de la le les des du et der die das und von zur zum".split())


def words(s):
    return [w for w in norm(s).split() if w not in STOP and len(w) > 1]


def _surnames(rec):
    out = set()
    for c in rec.creators or []:
        c = str(c)
        part = c.split(",")[0] if "," in c else (c.split()[-1] if c.split() else "")
        if len(norm(part)) > 2:
            out.add(norm(part))
    return out


def cluster(records: list):
    """Union-find over shared identifiers and matching titles. Returns {cluster_id: [records]}."""
    parent = {r.uid: r.uid for r in records}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_id = {}
    for r in records:
        for k in ("doi", "ia", "oclc", "isbn", "pmid", "arxiv", "osti"):
            v = str((r.identifiers or {}).get(k, "") or "").lower().strip()
            if v:
                by_id.setdefault((k, v), []).append(r.uid)
    for uids in by_id.values():
        for u in uids[1:]:
            union(uids[0], u)
    by_title = {}
    for r in records:
        w = words(r.title)
        if len(w) >= 2:
            by_title.setdefault(" ".join(w[:14]), []).append(r)
    for key, group in by_title.items():
        long_title = len(key.split()) >= 4
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                sa, sb = _surnames(a), _surnames(b)
                # long title + compatible authors = same work (any edition); short, generic titles
                # ("Experiments on phlogiston") merge only when both name an author in common
                if (sa & sb) or (long_title and (not sa or not sb)):
                    union(a.uid, b.uid)
    out = {}
    for r in records:
        out.setdefault(find(r.uid), []).append(r)
    return out


def apply(records: list, query_terms: list):
    """Cluster, mark earliest attestations, score obscurity and relevance. Mutates records."""
    clusters = cluster(records)
    summary = []
    wordings = [set(words(q)) for q in query_terms if words(q)]
    for cid, members in clusters.items():
        fams = sorted({FAMILY.get(m.provenance.connector, m.provenance.connector) for m in members})
        conns = sorted({m.provenance.connector for m in members})
        years = [m.year for m in members if m.year]
        y0 = min(years) if years else None
        cites = [m.cited_by for m in members if m.cited_by is not None]
        c = max(cites) if cites else None
        earliest = min(members, key=lambda m: (m.year or 9999, m.uid))
        for m in members:
            m.cluster = cid
            m.found_by = conns
            m.scores["families"] = fams
            m.scores["earliest_in_work"] = (m is earliest)
            m.scores["work_first_year"] = y0
            if len(years) > 1 and max(years) - min(years) > 2:
                m.scores["editions_span"] = [min(years), max(years)]
            # ---- directive 2: the rarely-seen score, every part shown ----
            pop = []
            if c is not None:
                pop.append(max(0.0, 1 - math.log10(c + 1) / 3))            # 0 cites -> 1.0, 999+ -> 0
            dl = m.scores.get("downloads")
            if isinstance(dl, (int, float)):
                pop.append(max(0.0, 1 - math.log10(dl + 1) / 5))           # IA downloads: 0 -> 1.0, 100k+ -> 0
            ed = m.scores.get("editions")
            if isinstance(ed, (int, float)) and ed > 0:
                pop.append(max(0.0, 1 - math.log10(ed) / 2))               # 1 edition -> 1.0, 100+ -> 0
            p = sum(pop) / len(pop) if pop else 0.5
            single = 1.0 if len(fams) == 1 else 0.5 if len(fams) == 2 else 0.0
            grey = 1.0 if m.kind in GREY else 0.0
            lang = 1.0 if m.language and not str(m.language).lower().startswith("en") and m.language not in ("und", "zxx") else 0.0
            parts = {"rarely cited/used": round(p, 2), "few independent sources": single, "grey or non-text": grey,
                     "not English": lang}
            m.scores["obscurity"] = round(100 * (0.45 * p + 0.2 * single + 0.2 * grey + 0.15 * lang))
            m.scores["obscurity_parts"] = parts
            m.scores["cited_by_work"] = c
            # ---- relevance guard: ON TOPIC = one wording's words are all in the title or summary
            #      (4+ word wordings need two thirds). Everything else is a full-text mention: kept, labelled.
            have = set(words(m.title + " " + (m.snippet or "")))
            fr = [len(w & have) / len(w) for w in wordings]
            m.scores["match"] = round(max(fr), 2) if fr else 1.0
            m.scores["on_topic"] = (not wordings) or any(f >= (1.0 if len(w) <= 3 else 0.67) for f, w in zip(fr, wordings))
        summary.append({"cluster": cid, "first_year": y0, "size": len(members), "families": fams,
                        "earliest": earliest.uid, "title": earliest.title[:200]})
    summary.sort(key=lambda s: (s["first_year"] or 9999))
    return clusters, summary


def oldest_first(records: list, earliest_only=True):
    rs = [r for r in records if (r.scores.get("earliest_in_work") or not earliest_only)]
    return sorted(rs, key=lambda r: (r.year is None, r.year or 0, -(r.scores.get("match") or 0)))


def rarest(records: list, n=25):
    rs = [r for r in records if r.scores.get("earliest_in_work") and r.scores.get("on_topic")]
    return sorted(rs, key=lambda r: -r.scores.get("obscurity", 0))[:n]


def decade_histogram(records: list):
    h = {}
    for r in records:
        if r.year and r.scores.get("earliest_in_work"):
            d = r.year // 10 * 10
            h[d] = h.get(d, 0) + 1
    return dict(sorted(h.items()))

