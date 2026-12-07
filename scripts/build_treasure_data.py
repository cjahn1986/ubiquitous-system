#!/usr/bin/env python3
"""Build the treasure project's structured data and embed it in the Research Console.

Reads   treasure/leads/lead-register.md, treasure/knowledge/*.md, treasure/data/src/*.json,
        treasure/data/{findings,hypotheses,runs,queue,databases}.json, treasure/data/geo/*.json,
        .claude/agents/<treasure agents>.md
Writes  treasure/data/{leads,timeline,symbols,sites}.json
        treasure/knowledge/07-database-registry.md
        the data block inside tools/treasure-console.html (between the DATA markers)

Run:    python3 -I scripts/build_treasure_data.py           # build + validate
        python3 -I scripts/build_treasure_data.py --check   # validate only, write nothing
Exit code 1 if validation finds errors.
"""
import json, re, sys, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "treasure"
DATA = T / "data"
KN = T / "knowledge"
CONSOLE = ROOT / "tools" / "treasure-console.html"
GRADES = set("ABCDEX")
STATUSES = {"new", "researching", "field-ready", "closed", "dormant"}
TEAM = ["folklore-archivist", "spanish-jesuit-historian", "symbol-analyst", "rock-art-specialist", "local-historian",
        "newspaper-miner", "people-tracer", "terrain-geology-analyst", "cipher-map-decoder", "evidence-skeptic",
        "field-legal-safety"]
errors, warnings = [], []


def load(p, key=None):
    d = json.loads(Path(p).read_text())
    return d[key] if key else d


# ------------------------------------------------------------------ leads
def build_leads():
    extra = load(DATA / "src/leads-extra.json")
    rows = []
    for ln in (T / "leads/lead-register.md").read_text().splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 7 or not cells[0].isdigit():
            continue
        num, name, area, typ, grade, status, case = cells[:7]
        ex = extra.get(num, {})
        slug = ex.get("slug") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
        g = re.findall(r"\b([A-EX])\b", grade)
        if status not in STATUSES:
            errors.append(f"lead {num}: status {status!r} not in {sorted(STATUSES)}")
        case_file = None
        m = re.search(r"\(([^)]+\.md)\)", case)
        if m:
            case_file = m.group(1)
        elif (T / "cases" / f"{slug}.md").exists():
            case_file = f"../cases/{slug}.md"
        rows.append({"id": f"L{int(num):02d}", "num": int(num), "slug": slug, "name": name, "area": area, "type": typ,
                     "grade_text": grade, "grade": (g[-1] if g else "D"), "status": status, "case_file": case_file,
                     "summary": ex.get("summary", ""), "sites": ex.get("sites", []), "years": ex.get("years", [])})
    if not rows:
        errors.append("no leads parsed from lead-register.md")
    return rows


# ------------------------------------------------------------------ timeline
CATS = [("conflict", r"massacre|war\b|attack|killing|gang|defeat|battle|robber"),
        ("religion", r"jesuit|franciscan|penitente|mission|parish|church"),
        ("mining", r"mine|mining|silver|gold|coal|ore|steel|smelt"),
        ("disaster", r"flood|dust bowl|fire|drown"),
        ("colonial", r"spanish|spain|anza|oñate|ulibarr|valverde|villasur|rivera|melgares|entrada|mexic|grant|humaña|archuleta|escalante|quivira|cuartelejo"),
        ("trade", r"fort|trading|trail|trapper|post"),
        ("exploration", r"pike|long expedition|frémont|fremont|gunnison|expedition|survey"),
        ("settlement", r".")]


def cat(text):
    t = text.lower()
    for c, rx in CATS:
        if re.search(rx, t):
            return c
    return "settlement"


def years(tok):
    m = re.search(r"(\d{4})(?:s)?(?:\s*[–-]\s*(\d{2,4}))?", tok)
    if not m:
        return None, None
    a = int(m.group(1)); b = m.group(2)
    if b:
        b = int(b) if len(b) == 4 else int(str(a)[: 4 - len(b)] + b)
    return a, b


def build_timeline():
    ev = []
    tl = (KN / "05-local-history-timeline.md").read_text().split("## Timeline", 1)[-1].split("\n## ", 1)[0]
    for ln in tl.splitlines():
        if not ln.startswith("- **"):
            continue
        line_events = []
        for tok, text in re.findall(r"\*\*([^*]+)\*\*\s*([^*]*)", ln):
            a, b = years(tok)
            text = re.sub(r"\s*\(see `[^`]+`\)", "", text.strip())
            if a is None:                     # a bold phrase, not a year: it belongs to the previous event
                if line_events:
                    e = line_events[-1]
                    e["text"] = (e["text"].rstrip(" ;") + "; " + tok.strip() + " " + text).strip()
                continue
            line_events.append({"year": a, "end": b, "label": tok.strip(), "text": text, "source": "05-local-history-timeline.md"})
        for e in line_events:
            e["text"] = e["text"].rstrip(".").strip(" —-;")
            e["category"] = cat(e["text"])
            if e["text"]:
                ev.append(e)
    for ln in (KN / "02-spanish-jesuit-colonial.md").read_text().splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) == 3 and re.search(r"\d{4}", cells[0]) and not cells[0].startswith("-"):
            a, b = years(cells[0])
            title = cells[1].replace("**", "")
            ev.append({"year": a, "end": b, "label": cells[0], "text": f"{title}: {cells[2].replace('**', '')}", "category": "colonial",
                       "source": "02-spanish-jesuit-colonial.md"})
    seen, out = set(), []
    for e in sorted(ev, key=lambda e: (e["year"], e["text"])):
        k = (e["year"], e["text"][:40])
        if k not in seen:
            seen.add(k); out.append(e)
    return out


# ------------------------------------------------------------------ symbols
def build_symbols():
    out, alts = [], []
    txt = (KN / "03-treasure-symbols-and-marks.md").read_text()
    for ln in txt.splitlines():
        m = re.match(r"\|\s*\*\*(.+?)\*\*(.*?)\|\s*(.+?)\s*\|\s*$", ln)
        if m:
            out.append({"sign": m.group(1).strip(), "qualifier": m.group(2).strip(" ()"),
                        "meanings": [s.strip() for s in m.group(3).split(";") if s.strip()],
                        "claimed_by": "treasure-hunter sign glossaries (1960s magazines onward); grade E until corroborated"})
    sec = txt.split("## Differential diagnosis", 1)[-1].split("## Diagnostic checklist", 1)[0]
    for ln in sec.splitlines():
        m = re.match(r"\d+\.\s+\*\*(.+?)\*\*\s*[—-]?\s*(.*)", ln.strip())
        if m:
            alts.append({"name": m.group(1).strip(), "note": m.group(2).strip()})
    if len(out) < 10:
        errors.append(f"symbols table parsed only {len(out)} rows")
    return {"signs": out, "alternatives": alts}


# ------------------------------------------------------------------ sites
def build_sites(leads):
    sites = load(DATA / "src/sites.json")
    by_site = {}
    for l in leads:
        for s in l["sites"]:
            by_site.setdefault(s, []).append(l["id"])
    for s in sites:
        s["leads"] = by_site.get(s["id"], [])
        if not (36.9 <= s["lat"] <= 41.1 and -109.1 <= s["lon"] <= -101.9):
            errors.append(f"site {s['id']} outside Colorado: {s['lat']},{s['lon']}")
    ids = {s["id"] for s in sites}
    for l in leads:
        for s in l["sites"]:
            if s not in ids:
                errors.append(f"lead {l['id']} references unknown site {s}")
    return sites


# ------------------------------------------------------------------ registry page
def build_registry_md(reg):
    leg = reg["legend"]
    lines = ["# Database registry: free online sources by subfield", "",
             f"> Generated from `treasure/data/databases.json` by `scripts/build_treasure_data.py` ({reg['updated']}). Edit the JSON, not this page.",
             "> Free resources only. Each entry records how it was checked and whether agents can reach it **from the cloud environment**:", ""]
    for k, v in leg["net_here"].items():
        lines.append(f"> - **{k}**: {v}")
    lines.append("")
    for sf, label in leg["subfields"].items():
        rows = [d for d in reg["databases"] if sf in d["subfields"]]
        lines += [f"## {label} ({len(rows)})", "", "| Source | What's in it | Reach | Search / API |", "|---|---|---|---|"]
        for d in rows:
            q = d.get("search_url_template") or d.get("api") or ""
            q = f"`{q}`" if q else "—"
            acc = d["net_here"] + ("" if d["access"] == "free" else f", {d['access']}")
            note = f" {d['notes']}" if d.get("notes") else ""
            lines.append(f"| [{d['name']}]({d['url']}) `{d['id']}` | {d['contains']}.{note} | {acc} | {q} |")
        lines.append("")
    return "\n".join(lines)


# ------------------------------------------------------------------ agents for the console
def build_agents(reg_ids):
    out = []
    for name in TEAM:
        p = ROOT / ".claude/agents" / f"{name}.md"
        if not p.exists():
            errors.append(f"missing agent file {p.name}"); continue
        txt = p.read_text()
        fm, body = txt.split("---", 2)[1], txt.split("---", 2)[2]
        desc = re.search(r"^description:\s*(.+)$", fm, re.M).group(1).strip()
        persona = body.split("## Read first", 1)[0].strip()
        reads = re.findall(r"`treasure/knowledge/([^`]+)`", body.split("## Read first", 1)[-1].split("##", 1)[0])
        dbsec = body.split("## Databases you query first", 1)[-1].split("## Reaching sources", 1)[0]
        dbs = re.findall(r"^- `([^`]+)`", dbsec, re.M)
        for d in dbs:
            if d not in reg_ids:
                errors.append(f"agent {name} lists unknown database {d}")
        if "```findings" not in body:
            errors.append(f"agent {name} lacks the findings contract")
        out.append({"name": name, "description": desc, "persona": persona, "reads": reads, "dbs": dbs})
    return out


# ------------------------------------------------------------------ validation
def validate_findings(findings, slugs):
    ids = set()
    for f in findings:
        fid = f.get("id")
        if not fid or fid in ids:
            errors.append(f"finding id missing or duplicated: {fid}")
        ids.add(fid)
        if f.get("grade") not in GRADES:
            errors.append(f"finding {fid}: bad grade {f.get('grade')!r}")
        if not f.get("claim"):
            errors.append(f"finding {fid}: empty claim")
        if f.get("case_id") not in slugs:
            warnings.append(f"finding {fid}: case_id {f.get('case_id')!r} has no lead in the register yet")
        for s in f.get("sources", []):
            if s.get("url") and not s["url"].startswith("https://"):
                errors.append(f"finding {fid}: non-https source url {s['url']}")


def main():
    check = "--check" in sys.argv
    reg = load(DATA / "databases.json")
    reg_ids = {d["id"] for d in reg["databases"]}
    if len(reg_ids) != len(reg["databases"]):
        errors.append("duplicate database ids")
    for d in reg["databases"]:
        if d["net_here"] not in reg["legend"]["net_here"]:
            errors.append(f"database {d['id']}: unknown net_here {d['net_here']}")
        for sf in d["subfields"]:
            if sf not in reg["legend"]["subfields"]:
                errors.append(f"database {d['id']}: unknown subfield {sf}")
        if not d.get("checked"):
            errors.append(f"database {d['id']}: no 'checked' record")
    leads = build_leads()
    slugs = {l["slug"] for l in leads}
    timeline = build_timeline()
    symbols = build_symbols()
    sites = build_sites(leads)
    findings = load(DATA / "findings.json", "findings")
    hypotheses = load(DATA / "hypotheses.json", "hypotheses")
    runs = load(DATA / "runs.json", "runs")
    queue = load(DATA / "queue.json", "queue")
    validate_findings(findings, slugs)
    for h in hypotheses:
        if h.get("grade") not in GRADES:
            errors.append(f"hypothesis {h.get('id')}: bad grade")
    agents = build_agents(reg_ids)
    knowledge = {p.name: p.read_text() for p in sorted(KN.glob("*.md"))}
    knowledge["TEAM.md"] = (T / "TEAM.md").read_text()
    geo = {"counties": load(DATA / "geo/counties.json"), "rivers": load(DATA / "geo/rivers.json")}
    blob = {"built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "leads": leads, "findings": findings,
            "hypotheses": hypotheses, "runs": runs, "queue": queue, "sites": sites, "timeline": timeline, "symbols": symbols,
            "registry": reg, "agents": agents, "knowledge": knowledge, "geo": geo}

    for w in warnings:
        print("warning:", w)
    if errors:
        for e in errors:
            print("ERROR:", e)
        sys.exit(1)
    print(f"ok: {len(leads)} leads, {len(findings)} findings, {len(hypotheses)} hypotheses, {len(timeline)} timeline events, "
          f"{len(symbols['signs'])} signs, {len(sites)} sites, {len(reg['databases'])} databases, {len(agents)} agents")
    if check:
        return
    for name, obj in (("leads", leads), ("timeline", timeline), ("symbols", symbols), ("sites", sites)):
        (DATA / f"{name}.json").write_text(json.dumps({name: obj}, indent=1, ensure_ascii=False) + "\n")
    (KN / "07-database-registry.md").write_text(build_registry_md(reg) + "\n")
    # re-read knowledge so the console carries the freshly generated registry page
    blob["knowledge"]["07-database-registry.md"] = (KN / "07-database-registry.md").read_text()
    if CONSOLE.exists():
        html = CONSOLE.read_text()
        payload = json.dumps(blob, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        block = f'<!--DATA:BEGIN-->\n<script type="application/json" id="tdata">{payload}</script>\n<!--DATA:END-->'
        new, n = re.subn(r"<!--DATA:BEGIN-->.*?<!--DATA:END-->", lambda m: block, html, flags=re.S)
        if n != 1:
            print("ERROR: console data markers not found exactly once"); sys.exit(1)
        CONSOLE.write_text(new)
        print(f"console data embedded: {len(payload) // 1024} KB")
    else:
        print("note: tools/treasure-console.html not found; skipped embedding")


if __name__ == "__main__":
    main()
