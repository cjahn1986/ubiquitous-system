#!/usr/bin/env python3
"""answerback.py - build and check the conductor's answer-back block (schema ube.answer/1).

The Orchestra (tools/orchestra.html) hands the conductor a brief with an "Answer-back id".
The conductor ends its reply with ONE fenced json block in this schema; the user pastes the
reply back into the Orchestra, which matches it to the question and renders it.
This script mirrors the browser's checks so the conductor can verify the block first.

  python3 -I scripts/answerback.py --template 1735329600000   # print a skeleton for that id
  python3 -I scripts/answerback.py --check reply.md            # check a reply (file or - for stdin)
  python3 -I scripts/answerback.py --demo                      # check a built-in example

Exit code 0 = the Orchestra will render it; 1 = it will be saved as plain text only.
Standard library only.
"""
import argparse, json, re, sys

SCHEMA = "ube.answer/1"
SURE4 = ["solid", "debated", "a guess", "a dream worth testing"]
AGENTS = ["conductor", "chemist", "botanist-pharmacologist", "plant-visionary", "pattern-theorist"]
FENCE = re.compile(r"```[ \t]*(?:json)?[ \t]*\r?\n(.*?)```", re.S | re.I)


def template(brief_id):
    return {
        "schema": SCHEMA, "brief_id": str(brief_id),
        "short": "1-3 plain sentences anyone could understand",
        "why": "a short explanation, with one everyday comparison if it helps",
        "steps": [{"do": "one action", "needs": "tools, cost, time"}],
        "sure": "solid | debated | a guess | a dream worth testing",
        "experts": [{"id": "chemist", "said": "what it found", "sure": "solid"}],
        "corrections": [{"twin": "botanist-pharmacologist", "claim": "what the browser twin said",
                         "fix": "what is actually right"}],
        "sources": [{"title": "source name", "url": "https://..."}],
        "deeper": "what else the team could explain",
    }


def extract(text):
    """Return (obj, error). Uses the LAST fenced block that parses as ube.answer/1, like the browser."""
    text = text[:60000]
    blocks = FENCE.findall(text)[::-1]
    if re.fullmatch(r"\s*\{.*\}\s*", text, re.S):
        blocks.append(text)
    err = "no answer-back JSON block found"
    for b in blocks:
        try:
            o = json.loads(b)
        except json.JSONDecodeError as e:
            err = f"the JSON block has a syntax error ({e.msg}, line {e.lineno})"
            continue
        if not isinstance(o, dict) or o.get("schema") != SCHEMA:
            err = f'a JSON block was found, but it is not schema "{SCHEMA}"'
            continue
        return o, None
    return None, err


def check(o):
    """Return (errors, warnings). Errors stop rendering; warnings are fixed up by the browser."""
    errs, warn = [], []
    s = lambda k: isinstance(o.get(k), str) and o[k].strip()
    if not s("short"):
        errs.append('"short" (the short answer) is missing or empty')
    if not o.get("brief_id"):
        warn.append('"brief_id" is missing: the Orchestra will only match it if pasted right after its question')
    if o.get("sure") not in SURE4:
        warn.append(f'"sure" must be one of {SURE4}; it will show as "a guess"')
    for k, n in (("steps", 8), ("experts", 8), ("corrections", 12), ("sources", 15)):
        v = o.get(k, [])
        if not isinstance(v, list):
            warn.append(f'"{k}" should be a list; it will be ignored')
        elif len(v) > n:
            warn.append(f'"{k}" has {len(v)} items; only the first {n} are shown')
    for e in o.get("experts", []) if isinstance(o.get("experts"), list) else []:
        if isinstance(e, dict):
            if e.get("id") not in AGENTS:
                warn.append(f'expert id "{e.get("id")}" is not one of {AGENTS} (shown without its icon)')
            if e.get("sure") and e["sure"] not in SURE4:
                warn.append(f'expert "{e.get("id")}" has an unknown sure label; it will be hidden')
    for c in o.get("corrections", []) if isinstance(o.get("corrections"), list) else []:
        if isinstance(c, dict) and not (c.get("fix") or c.get("claim")):
            warn.append("a correction has neither claim nor fix; it will be dropped")
    for x in o.get("sources", []) if isinstance(o.get("sources"), list) else []:
        u = x.get("url", "") if isinstance(x, dict) else ""
        if u and not re.match(r"^https?://[^\s\"'<>]+$", str(u), re.I):
            warn.append(f"source url {u!r} is not a plain http(s) link; the link will be dropped")
    for k in ("short", "why", "deeper"):
        if isinstance(o.get(k), str) and len(o[k]) > 4000:
            warn.append(f'"{k}" is over 4,000 characters; it will be cut')
    return errs, warn


DEMO = """Here is the full answer in the conductor format...

```json
{"schema":"ube.answer/1","brief_id":"1735329600000",
 "short":"Caffeine blocks adenosine, the brain's 'sleep pressure' signal, so it delays and lightens sleep.",
 "why":"Adenosine builds up while you are awake, like sand in an hourglass. Caffeine sits in its receptors without triggering them.",
 "steps":[{"do":"Stop caffeine 8 hours before bed for two weeks and log your sleep in Pattern Tracker","needs":"free, 1 min/day"}],
 "sure":"solid",
 "experts":[{"id":"botanist-pharmacologist","said":"Adenosine A1/A2A antagonist; half-life about 5 h (range 2-10 h).","sure":"solid"}],
 "corrections":[{"twin":"botanist-pharmacologist","claim":"Evidence base: unknown","fix":"Europe PMC timed out in the browser; there are many systematic reviews."}],
 "sources":[{"title":"ChEMBL: caffeine","url":"https://www.ebi.ac.uk/chembl/compound_report_card/CHEMBL113/"}],
 "deeper":"Why some people are fast or slow caffeine metabolisers (CYP1A2)."}
```"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", metavar="FILE", help="reply text to check (- for stdin)")
    g.add_argument("--template", metavar="ID", help="print a skeleton block for this answer-back id")
    g.add_argument("--demo", action="store_true", help="check a built-in example")
    a = ap.parse_args()
    if a.template:
        print("```json\n" + json.dumps(template(a.template), indent=1, ensure_ascii=False) + "\n```")
        return 0
    text = DEMO if a.demo else (sys.stdin.read() if a.check == "-" else open(a.check, encoding="utf-8").read())
    o, err = extract(text)
    if err:
        print(f"NOT RENDERABLE: {err}. The Orchestra would save the reply as plain text only.")
        return 1
    errs, warn = check(o)
    for w in warn:
        print("warning:", w)
    if errs:
        print("NOT RENDERABLE:", "; ".join(errs))
        return 1
    print(f'OK: renders in the Orchestra (brief_id {o.get("brief_id")!s}, sure "{o.get("sure")}", '
          f'{len(o.get("corrections") or [])} correction(s) to the browser twins, {len(o.get("sources") or [])} source(s)).')
    return 0


if __name__ == "__main__":
    sys.exit(main())
