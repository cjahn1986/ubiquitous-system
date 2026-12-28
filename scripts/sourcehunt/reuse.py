"""Text reuse: spot copying, plagiarism and circular sourcing by comparing the actual words.

Method (standard, transparent, stdlib only):
- Shingles: every run of 5 consecutive normalized words. Two texts that share many shingles
  share wording, not just topic. Common phrases ("in the present study we") appear in many
  texts, so a shingle seen in more than ``BOILER`` records of a run is ignored as boilerplate.
- Containment: shared shingles / the smaller text's shingles. 1.0 means one text is wholly inside
  the other. That catches a copy embedded in a longer text, where Jaccard similarity would not.
- Passages: the longest word-for-word runs (difflib), so a person can read the overlap.
- Direction: when years differ, the earlier text is the candidate source. That is a lead about
  who copied whom, not proof: both may copy a third, older text. The origin-tracer checks.
"""
from __future__ import annotations

import difflib
import html
import re
from collections import Counter, defaultdict

from .core import norm

N = 5            # words per shingle
BOILER = 12      # a shingle in more than this many records is boilerplate
MIN_SHARED = 8   # at least this many shared shingles before a pair is reported
MIN_CONTAIN = 0.4


def words(text: str) -> list[str]:
    return norm(html.unescape(text or "")).split()


def shingles(ws: list[str], n: int = N) -> set[str]:
    return {" ".join(ws[i:i + n]) for i in range(max(0, len(ws) - n + 1))}


def passages(wa: list[str], wb: list[str], min_words: int = 8, top: int = 3) -> list[str]:
    sm = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
    blocks = sorted((b for b in sm.get_matching_blocks() if b.size >= min_words), key=lambda b: -b.size)[:top]
    return [" ".join(wa[b.a:b.a + b.size]) for b in blocks]


def compare(text_a: str, text_b: str, n: int = N) -> dict:
    """Compare two texts. Returns sizes, shared shingles, containment both ways, Jaccard and passages."""
    wa, wb = words(text_a), words(text_b)
    sa, sb = shingles(wa, n), shingles(wb, n)
    inter = sa & sb
    out = {"words_a": len(wa), "words_b": len(wb), "shingles_a": len(sa), "shingles_b": len(sb),
           "shared": len(inter),
           "a_in_b": round(len(inter) / len(sa), 3) if sa else 0.0,     # how much of A appears in B
           "b_in_a": round(len(inter) / len(sb), 3) if sb else 0.0,
           "jaccard": round(len(inter) / len(sa | sb), 3) if sa | sb else 0.0}
    out["containment"] = max(out["a_in_b"], out["b_in_a"])
    out["passages"] = passages(wa, wb) if inter else []
    out["verdict"] = verdict(out)
    return out


def verdict(c: dict) -> str:
    k = c["containment"]
    if c["shared"] < MIN_SHARED and k < 0.8:
        return "no meaningful shared wording"
    if k >= 0.8:
        return "near-identical wording: same text (a copy, reprint, duplicate deposit or a common source)"
    if k >= 0.4:
        return "substantial shared wording: likely copying or a shared source"
    return "some shared wording: quotation or common phrasing; read the passages"


def html_text(raw: str) -> str:
    """Visible text of an HTML page (scripts/styles dropped). Good enough for comparing wording."""
    raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return " ".join(html.unescape(raw).split())


def within_run(records, text_of=lambda r: r.snippet) -> dict:
    """Find pairs of DIFFERENT works whose summaries share wording. Returns {uid: [finding, ...]}.

    Witnesses of the same work (same cluster) are expected to match and are skipped."""
    sh, ws = {}, {}
    for r in records:
        w = words(text_of(r) or "")
        if len(w) >= 25:                      # too short to say anything
            ws[r.uid], sh[r.uid] = w, shingles(w)
    df = Counter(s for v in sh.values() for s in v)
    index = defaultdict(list)
    for uid, ss in sh.items():
        for s in ss:
            if df[s] <= BOILER:
                index[s].append(uid)
    pair_shared = Counter()
    for uids in index.values():
        if len(uids) > 1:
            for i, a in enumerate(uids):
                for b in uids[i + 1:]:
                    pair_shared[(a, b) if a < b else (b, a)] += 1
    by_uid = {r.uid: r for r in records}
    found = defaultdict(list)
    for (a, b), n in pair_shared.items():
        ra, rb = by_uid[a], by_uid[b]
        if ra.cluster and ra.cluster == rb.cluster:
            continue
        if n < MIN_SHARED:
            continue
        k = n / min(len(sh[a]), len(sh[b]))
        if k < MIN_CONTAIN:
            continue
        for me, other in ((ra, rb), (rb, ra)):
            found[me.uid].append({"other": other.uid, "other_title": other.title[:160], "other_year": other.year,
                                  "shared": n, "containment": round(k, 3),
                                  "earlier": ("other" if (other.year or 9999) < (me.year or 9999) else
                                              "this" if (me.year or 9999) < (other.year or 9999) else "same or unknown"),
                                  "passage": (passages(ws[me.uid], ws[other.uid], top=1) or [""])[0][:300]})
    return found
