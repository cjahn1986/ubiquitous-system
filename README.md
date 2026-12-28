# Ubiquitous System

## 🏛️ Research Hub — `tools/research/index.html`

A research workspace for connecting modern subjects with ancient ones across disciplines, and finding what lies between them. Runs in your browser: offline-capable, open data, no keys, and your data stays with you.

| Piece | What it does |
|---|---|
| **Archive** | Drop in PDFs, text, HTML, TEI XML, notes. Text is extracted and indexed at the passage level. |
| **Search & cross-reference** | Accent-insensitive search across everything (λογος finds λόγος); "related in your archive"; select any passage → find it elsewhere. |
| **Web** | Wikipedia, Wikidata, Wiktionary, OpenAlex, Crossref, Internet Archive, Project Gutenberg. Every result is checked against your archive; import with one click. |
| **Classics** | 2,275 Greek & Latin works (Perseus + First1KGreek, CC BY-SA), 807 with English, loaded on demand. |
| **Translation matrix** | Original and English side by side, aligned by citation. Click a word for grammar, meaning, its likely English counterpart, dictionaries, etymology. Word-by-word interlinear per line. |
| **Reading packs** | Ready-made sets of primary texts, original beside translation, aligned for the matrix. First pack: **Logos ↔ Information**: John 1, all of Heraclitus's fragments, Aristotle *De anima* II.12 and III.2 (Archive → 📚 Reading packs). |
| **Etymology** | Lineages and cognates from Wiktionary, cached offline; import slot for the **Offline Etymology Engine**. |
| **Mind map** | Concepts, people, places, texts, words, events, open questions, colored by type, era or discipline. **Gap finder:** pairs your sources mention together but you haven't linked, structural holes, ancient↔modern bridges, recurring names not yet mapped. |
| **Data** | Data points with units and evidence on one BCE→CE timeline; CSV for the Pattern Tracker. |
| **Examine & debate** | 🎓 *Examine me* on a node or trail, ⚖️ *Debate* on a link: requests the agents pick up. Verdicts (supported / plausible / contested / unsupported / refuted) are drawn on the map. |
| **Trails** | Each investigation is a line: question → sources → findings → hypotheses → conclusions. While a trail is active, everything you save is logged to it. |

**Run it with the bridge** (recommended): from the repo folder run `python3 scripts/hub_bridge.py` and open http://localhost:8000/research/. Select text anywhere for the action bar.

**With the agents:** while the hub is open through the bridge, its data is kept in `research/hub-export.json` for the agents, and whatever they write (`research/hub-import-<agent>.json`) shows up in your hub within seconds. 🌉 in the header shows the bridge is connected; the terminal prints one line per transfer. Just ask the conductor in Claude Code. `research/` is git-ignored: your research never gets committed.

**Findings:** results you choose to keep go in [`findings/`](findings/): public hub-import files, e.g. the verdict of the Logos ↔ Information debate.

*Without the bridge* (`cd tools && python3 -m http.server 8000`, or the GitHub Pages URL) everything works the same, but you move data by hand: *Hub & agents → Export everything* → save as `research/hub-export.json`; import the agents' files with *Import / merge*.

**Licences:** classical texts are CC BY-SA (Perseus Digital Library, Open Greek and Latin); pdf.js is Apache-2.0 (`tools/research/vendor/pdfjs-LICENSE`). The Loeb Classical Library itself is copyrighted, but pre-1929 volumes are public domain and importable from the Internet Archive.

---

# Science agents for Claude Code

Claude Code subagents for chemistry, for botany / molecular biology / pharmacology, and for poppy, cannabis and tobacco, plus a small computational toolkit they use to check numbers and structures instead of recalling them.

## Contents

| Path | What it is |
|---|---|
| `.claude/agents/{archivist,cross-referencer,web-scout,classicist,etymologist,cartographer,data-steward,trail-keeper}.md` | The Research Hub team, one per piece, coordinated by the conductor |
| `.claude/agents/socratic-examiner.md` | Finds what you think you know but don't yet understand; your gaps become open questions on the map. Ask "examine me on X", press 🎓 in the hub, or run `claude --agent socratic-examiner` for a live session |
| `.claude/agents/{advocate,skeptic}.md` | A debate on any hypothesis: the strongest honest case for it, the hardest fair test of it; the conductor records the verdict on the map (press ⚖️ on a link) |
| `scripts/hub.py`, `scripts/classics.py`, `scripts/etym.py` | The research team's hands: read the hub export / write imports; fetch and align classical texts; offline etymology database |
| `.claude/agents/pattern-theorist.md` | The `pattern-theorist`: the science of patterns across nature, society, math and information — complexity, fractals, networks, chaos, scaling laws, morphogenesis, cycles, biomimicry — with the discipline to tell a real pattern from a fooling one |
| `.claude/agents/conductor.md` | The `conductor`: routes questions to all four teams (science, Source Hunt, Research Hub, treasure), combines their answers, and turns them into the simplest explanation and process. **Default main agent in this repo** (via `.claude/settings.json`) |
| `.claude/settings.json` | Sets `"agent": "conductor"` (remove that line to get a plain Claude session) and a cloud-only startup hook that installs `requirements.txt` |
| `.claude/agents/chemist.md` | The `chemist` subagent: every branch of chemistry |
| `.claude/agents/plant-visionary.md` | The `plant-visionary` subagent: visionary world expert on *Papaver somniferum* and the Papaveraceae, *Cannabis* and the Cannabaceae, *Nicotiana* and the Solanaceae |
| `.claude/agents/botanist-pharmacologist.md` | The `botanist-pharmacologist` subagent: botany, ethnobotany, phytochemistry, molecular biology, pharmacology and toxicology |
| `.claude/skills/chem-tools/SKILL.md` | The `chem-tools` skill: tells Claude when and how to use the toolkit |
| `.claude/skills/chem-tools/chemtool.py` | The toolkit script |
| `research/` + `scripts/sourcehunt.py` | **Source Hunt**: a general research system. Seven research agents and a live console (`tools/source-hunt.html`) search 14 open archives at once, walk citation chains, check for copied text, re-run saved hunts and hand sources to Synoptic, **oldest first** and **obscure first**, and **never fabricate**: every source is a saved API response anyone can re-check. See `research/README.md` |
| `synoptic/` | **Synoptic**: a local research platform (document library with OCR, quote-anchored claims, entities, research questions laid side by side, citations and provenance reports, a bridge to `scripts/patterns.py` and `analogy.py`, assisted extraction with an owner review queue, the `syn` gateway and a dashboard). See `synoptic/README.md` |

## Colorado treasure research

A second team in the same repo: research on lost mines, buried caches, Spanish and Jesuit legends, treasure
symbols, rock art and local history of southern and eastern Colorado (Pueblo County, the Wet Mountains, the
Sangre de Cristos, the Arkansas Valley, the SE plains). Every claim is graded A–E (or X, contradicted);
unconventional ideas are investigated, not dismissed. Full brief: [`treasure/TEAM.md`](treasure/TEAM.md).

| Path | What it is |
|---|---|
| `.claude/skills/hunt/` | `/hunt <lead or question>`: dispatches the treasure agents in parallel, stress-tests, writes the case |
| `.claude/skills/sync-console/` | `/sync-console`: merges work exported from the console back into the repo |
| `.claude/agents/` (11 files) | `folklore-archivist`, `newspaper-miner`, `people-tracer`, `spanish-jesuit-historian`, `local-historian`, `symbol-analyst`, `rock-art-specialist`, `terrain-geology-analyst`, `cipher-map-decoder`, `evidence-skeptic`, `field-legal-safety` |
| `treasure/knowledge/` | Regional reference library, plus `07-database-registry.md`: 78 free sources by subfield, each with how it was checked |
| `treasure/data/` | Leads, findings, hypotheses, sites, timeline, symbols, registry, map geography (JSON) |
| `tools/treasure-console.html` | Interactive Research Console. Offline in any browser; agent runs and live Firecrawl search when hosted on claude.ai |
| `scripts/treasure.py` | `units`, `walk` (waybills with declination and unit spread), `sun` (azimuths, equinoxes), `align` (do marks line up beyond chance?), `grade` |
| `scripts/build_treasure_data.py` | Rebuilds the data, the registry page and the console's embedded data; validates everything |
| `scripts/fetch_treasure_geo.py` | Refreshes county boundaries (Census TIGERweb), rivers (USGS NHD) and place coordinates (Wikipedia) |
| `treasure/evals/` | Known-answer benchmarks for checking the agents |

The conductor routes treasure questions to `/hunt` automatically. The two teams meet at the `pattern-theorist`:
when a theory rests on marks "lining up", test it against a null (`python3 scripts/treasure.py align`).

## Setup

Use a virtual environment: Ubuntu 23.04+, Debian 12+ and recent Fedora and Homebrew Pythons refuse a
system-wide `pip install` with `error: externally-managed-environment` (PEP 668). On Ubuntu/Debian,
first `sudo apt install python3-venv python3-full`. Then, from the repository folder:

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
python -m pip install -r requirements.txt
```

`requirements.txt` lists the whole stack, with notes on which script uses what. Activate the venv again
(`source .venv/bin/activate`) in each new terminal before running `scripts/`. In Claude Code **cloud**
sessions you don't need to do anything: a startup hook (`.claude/settings.json` → `scripts/install_pkgs.sh`)
installs it automatically, and it does nothing on your own computer.
Synoptic has its own one-step installer: see [`synoptic/README.md`](synoptic/README.md).

Name lookups use PubChem, so `pubchem.ncbi.nlm.nih.gov` must be reachable (in Claude Code cloud environments, add it to the allowed hosts).

## Network

Live database lookups need these hosts reachable (in Claude Code cloud environments, add them to the allowed hosts): `pubchem.ncbi.nlm.nih.gov`, `eutils.ncbi.nlm.nih.gov`, `blast.ncbi.nlm.nih.gov`, `rest.uniprot.org`, `www.ebi.ac.uk` (ChEMBL), `rest.kegg.jp`, `data.rcsb.org` (PDB), `api.gbif.org`, `clinicaltrials.gov`, `webbook.nist.gov`, `en.wikipedia.org`.
Kew POWO and the IUPHAR Guide to Pharmacology API refuse scripted requests; the agents use GBIF, ChEMBL or web search instead.

## Use

Open this repo in Claude Code and just ask: the conductor answers, calling specialists as needed. Elsewhere, start it with `claude --agent conductor`.

Open this repo in Claude Code and ask, e.g. *"Have the chemist agent explain the mechanism of the Diels–Alder reaction"* or *"Ask the botanist-pharmacologist how hyperforin in St John's wort causes drug interactions."*
To make the agent available in every project, copy `.claude/agents/` and `.claude/skills/` into `~/.claude/`.

### Toolkit commands

```bash
python3 .claude/skills/chem-tools/chemtool.py mw "CuSO4·5H2O"          # molar mass + % composition (formula or SMILES)
python3 .claude/skills/chem-tools/chemtool.py name2smiles caffeine     # name -> SMILES, IUPAC, InChIKey (PubChem)
python3 .claude/skills/chem-tools/chemtool.py props ibuprofen          # logP, TPSA, H-bond donors/acceptors, Lipinski
python3 .claude/skills/chem-tools/chemtool.py element Fe               # element data
python3 .claude/skills/chem-tools/chemtool.py balance "C8H18 + O2 -> CO2 + H2O"
```

`balance` handles neutral species only; ionic redox equations are balanced by half-reactions.

## Beta
This is **v0.1.0-beta**. Start with **`tools/orchestra.html`**: ask one question and watch quick browser
twins of the agents look things up, then copy a brief for the full agents in Claude Code. Paste their
reply back and the journal shows the team's answer, including where the twins were wrong.
Browser tools live in `tools/` (installable PWA, works offline, dark mode);
Claude Code agents live in `.claude/`. See **[BETA.md](BETA.md)** for how to run and what to test.
Live (if GitHub Pages is enabled): https://cjahn1986.github.io/ubiquitous-system/
