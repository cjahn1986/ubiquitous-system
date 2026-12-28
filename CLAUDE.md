# Ubiquitous System — project memory

A personal workshop of Claude Code **agents** + browser **tools** for studying
patterns (in nature, society, knowledge) and putting them to use. Built
conversationally; open-data, no-keys, privacy-first ethos throughout.

## Layout
```
.claude/agents/      the agent team (loaded by Claude Code in this repo)
tools/               self-contained browser apps (no build, no deps, open in a browser)
tools/research/      the Research Hub (multi-file, still no build; see below)
scripts/             Python helpers the agents run (stack: `pip install -r requirements.txt`)
requirements.txt     the Python stack, annotated by which script/agent uses each package
research/            PRIVATE and git-ignored (hub exports/imports, caches, debates, Source Hunt runs) — never
                     commit — EXCEPT Source Hunt's public README.md, PROTOCOL.md, registry.json (un-ignored)
findings/            research results the user chose to keep (PUBLIC): hub-import files + README index
treasure/            the Colorado treasure project (TEAM.md, knowledge, cases, data); console tools/treasure-console.html
README.md            human-facing overview
synoptic/            Synoptic research platform, Phases 1–4 (own CLAUDE.md, BRIEF.md, tests; `syn` CLI)
```

## Agents
- **conductor** — the default agent here (`.claude/settings.json` sets `"agent":"conductor"`, plus the
  cloud-only SessionStart hook that installs the Python stack).
  Routes a question to the specialists, combines answers, and translates them into the
  simplest explanation + smallest workable process for the user. Calls the specialists below.
- **chemist** — all of chemistry; uses the `chem-tools` skill for verified numbers/structures.
- **botanist-pharmacologist** — plants, molecular biology, pharmacology; evidence-graded.
- **plant-visionary** — poppy/cannabis/tobacco in depth; history + bold hypotheses, labeled.
- **pattern-theorist** — the science of patterns; **core discipline: test every pattern
  against a null before believing it.** Its hands are `scripts/patterns.py`.
- **Source Hunt team** (finding + verifying sources) — `research-lead` (start here) + `archive-diver`, `scholar-tracker`,
  `obscurity-hunter`, `media-archivist`, `origin-tracer`, `fidelity-auditor` (read-only). All bound by
  `research/PROTOCOL.md`: **never fabricate** (a source = something `scripts/sourcehunt.py` fetched and saved;
  everything else is a *lead*), **oldest first**, **obscure first**. Skill: `.claude/skills/source-hunt`.
- **Research Hub team** (reading + connecting sources in the user's hub; conductor routes to them — see "Research mode" in conductor.md):
  **archivist** (catalogue/clean sources), **cross-referencer** (parallels/echoes/contradictions with
  exact refs), **web-scout** (open web + literature vs the archive), **classicist** (original beside
  translation; `scripts/classics.py`), **etymologist** (`scripts/etym.py`; offline engine first),
  **cartographer** (mind map, gaps, ancient↔modern bridges), **data-steward** (numbers with units,
  BCE-aware dates, quotes), **trail-keeper** (continuity: where a trail stands, open threads, logging).
  **socratic-examiner** (finds what the user thinks they know but doesn't understand; ledger in
  `research/examinations/`, gaps → question nodes), **advocate** + **skeptic** (debate a hypothesis; record in
  `research/debates/`; the conductor writes the verdict with `hub.py add verdict`).
  All read `research/hub-export.json` via `scripts/hub.py` and write `research/hub-import-<agent>.json`.
  Hub → agent requests: 🎓/⚖️ buttons set `req: 'examine'|'debate'` on a node/link/trail; `hub.py requests` lists them.
  Link/node `status`: hypothesis | supported | plausible | contested | unsupported | refuted (+ `verdict` {note, by, at}).
  The **bridge** (`scripts/hub_bridge.py`) moves these automatically while the hub is open through it.

## Tools (in `tools/`, open the file in a browser; the UI is dark-mode only)
- **orchestra.html** — the agent stage. One question in; the conductor routes it (transparent keyword +
  entity scoring) to **browser twins** of the four specialists, each doing real keyless lookups:
  chemist (PubChem structure/formula/mass %/rule-of-five gauges), botanist-pharmacologist (GBIF lineage,
  ChEMBL mechanism, Europe PMC + ClinicalTrials.gov *evidence ladder*: counts, never verdicts),
  plant-visionary (curated lineage timelines + what-if sparks with a literature *novelty meter*),
  pattern-theorist (pattern-lens radar + live 1,000-shuffle null test on numbers or tracker data).
  Each twin was audited by its specialist (Dec 2026): drift-aware verdicts (no "solid" below n=20; detrended
  local-peak cycles; differenced pairs vs a max-over-pairs null), rule of five only for drug-like organics,
  title/abstract evidence queries + a safety rung, ChEMBL phase read correctly, corrected visionary sparks.
  Every animation reports real state (route width = relevance, ring = sources answered, dots = findings).
  Produces the conductor-format answer + a markdown **brief for the real conductor** (copy/paste into
  Claude Code) and a local journal (`ube.journal`). The team's reply comes back by paste: a `ube.answer/1`
  JSON block is validated, matched to its question by id and rendered (plain text still saves).
  URL params: `?q=…&agent=<id>`.
- **index.html** — hub: launches the tools, lists the agents, holds a shared
  "tracked concepts" store (localStorage) with JSON export/import. No lock-in.
- **pattern-tracker.html** — log real-world data (any metrics) and surface trends, cycles,
  correlations and anomalies, each tested against a null; correlation is never called causation.
- **node-explorer.html** — pulls open knowledge nodes (Wikipedia, Wikidata, ConceptNet,
  OpenAlex) and generates **known / adjacent / theoretic** uses. Runs client-side; a
  blocked source degrades gracefully. In-session, only Wikipedia + the allow-listed science
  APIs are reachable (see Network); the rest work in the user's own browser.
- **source-hunt.html** — the live research console for Source Hunt (served by `python3 scripts/sourcehunt.py serve`
  at http://127.0.0.1:8777; opened as a file it is an offline viewer for any `run.json`). Live source lanes + event
  stream, then Oldest first / Timeline / Rare finds / Verification ledger / Analysis / Export (brief for research-lead).
- **decision-matrix.html** — interactive weighted decision matrix (mirror of `scripts/decide.py`); shows
  the perturbation win-share and copies a "challenge my decision" brief for the conductor.
- Cross-links: Node Explorer analogies and Pattern Tracker insights open the Orchestra pre-filled.
- **research/index.html — Research Hub.** Purpose (user's words): connect modern and ancient subjects
  across disciplines and find what exists *between* them; fill the gaps in what they know.
  Classic `<script>` files in `research/js/` (no modules, so it also opens from `file://`), shared `RH`
  namespace. Data in IndexedDB (`research-hub` db: docs, files, nodes, links, trails, data, etym, meta).
  - `core.js` storage, state, accent-folding (Greek/Latin/Hebrew), passage BM25 index, tf-idf doc similarity
  - `tei.js` CTS/TEI parsing + original↔translation alignment (exact refs → numeric ranges → proportional)
  - `web.js` keyless sources (Wikipedia, Wikidata, Wiktionary, OpenAlex, Crossref, Internet Archive, Gutendex),
    importers, Alpheios morphology, Wiktionary wikitext cleaner
  - `etym.js` Wiktionary etymology parsing, lineage builder, **Offline Etymology Engine import** (JSON or
    etymology-db CSV); `app.js` router, modal, selection toolbar, active-trail logging
  - views: archive/doc/search/web, classics/matrix, etym/map(+gap finder), data/trails/settings
  - `data/classics-catalog.js` generated by `scripts/build_classics_catalog.py` (2,275 works, 807 with English)
  - `vendor/` pdf.js 3.11.174 (Apache-2.0). Service worker caches it all (bump `CACHE` in sw.js on changes).
  - `data/packs/` **reading packs**: ready-made hub imports of primary texts, original beside a public-domain
    translation, aligned for the matrix (Archive → 📚 Reading packs; `index.json` lists them; stable doc ids, so
    reloading refreshes instead of duplicating). `logos-information.json`: John 1 (WH/WEB), Heraclitus all
    fragments (Diels/Burnet, matched via Diels' Bywater numbers; hand matches documented in the doc notes),
    De anima II.12 + III.2 (Bekker 1837 with Bekker lines from Ross / Hicks 1907, hand-cleaned). Agents can
    read a pack directly: `hub.py search … --export tools/research/data/packs/logos-information.json`.

## Scripts (`python3 scripts/<x>.py ...`, run with `-I` on untrusted data)
- **patterns.py** — powerlaw | network | fractal | entropy | cycles | benford. Each returns
  a *verdict vs a null*, not just a number. `--demo` on any command to see it work.
- **decide.py** — weighted decision matrix (SAW + TOPSIS + weight-perturbation stability);
  reports when methods disagree or the ranking is fragile. `--demo` ranks this roadmap.
- **sourcehunt.py** (+ package `scripts/sourcehunt/`, stdlib only) — hunt | show | audit | add-url | lead | chain
  (citation chains) | compare (shared wording) | watch (saved hunts + diff) | send (into Synoptic via `syn add`) |
  sources | runs | serve. 14 keyless connectors (incl. Wikisource, Commons); fetches only http(s) and honours
  Retry-After; runs saved (git-ignored) in `research/runs/<id>/` with every raw response by sha256. 27 tests:
  `python3 -I -m unittest discover -s scripts/sourcehunt/tests` (incl. a real `syn` round-trip in a temp
  SYNOPTIC_HOME). Design: `research/README.md`; extra archives with search links: `research/registry.json`.
- **answerback.py** — builds (`--template ID`) and checks (`--check FILE`) the conductor's answer-back
  block (schema `ube.answer/1`); mirrors the Orchestra's parser, so OK here means it renders there.
- **hub.py** — Research Hub data for agents: stats | docs | text | search | xref | gaps | map | trail | data |
  requests | cooccur (hypergeometric null test of co-mention, passage + source level) on an export;
  `add node|link|step|data|doc|verdict|resolve OUT --by AGENT` writes importable additions.
- **hub_bridge.py** — the bridge: run it instead of `http.server`; serves `tools/` on 127.0.0.1:8000 (same origin
  as before, so browser data persists) and syncs automatically: hub → `research/hub-export.json` (debounced on
  change), `research/hub-import-*.json` → hub (settled 2 s, validated, claimed per tab, moved to
  `research/bridge/delivered/`; invalid → `rejected/`). One terminal line per transfer. API requires header
  `X-Hub-Bridge: 1` + localhost Host. Client: `tools/research/js/bridge.js` (🌉 pill in the header).
  A version with transport controls (stop, agent isolation, kept-off sources, review, verbose log) is on
  branch `bridge-with-controls` — the user chose the simple one.
- **classics.py** — find | get | align | to-hub over the Perseus/First1KGreek catalogue (raw.githubusercontent).
- **etym.py** — build (etymology-db CSV or Offline Etymology Engine JSON → `research/etym.sqlite`) | subset |
  lineage | relatives | online.
- **build_classics_catalog.py** — regenerate the classics catalogue from sparse clones of the corpora.
- **packs/logos_information/build.py** — rebuild that reading pack from its open sources (cached in
  `research/cache/packs/`); the hand-cleaned Hicks English lives in `deanima_en.py`.
- **analogy.py** — structural-analogy strength scorer (bridge/surprise/mechanism/specificity);
  ranks which cross-domain analogy is worth testing first. Mirrors the ranker in node-explorer.

## Treasure research (second team)
- Brief, grades and file map: `treasure/TEAM.md`. Entry point: the `hunt` skill (`/hunt`); the conductor invokes it.
- Agents: folklore-archivist, newspaper-miner, people-tracer, spanish-jesuit-historian, local-historian,
  symbol-analyst, rock-art-specialist, terrain-geology-analyst, cipher-map-decoder, evidence-skeptic (read-only),
  field-legal-safety. Each ends its answer with a ```findings JSON block (schema in TEAM.md).
- Data lives in `treasure/data/*.json`; after editing knowledge, leads, agents or data run
  `python3 -I scripts/build_treasure_data.py` (validates, regenerates `07-database-registry.md`, re-embeds console data).
- Console: `tools/treasure-console.html` (offline-capable; cached by `sw.js`). Console work returns via `/sync-console`.
- Network: many archive hosts are blocked in cloud sessions; `treasure/data/databases.json` records `net_here` per
  source. Firecrawl (connector) can reach most blocked ones. Never fetch `browser-only` sources (OldMapsOnline forbids AI access).

## Conventions
- **Commits:** branch off `main` if needed; the human asks before PRs. Commit author
  `cjahn1986`. Append the Claude attribution lines the session's current system reminder
  specifies (they change per session — do not hard-code a model name here).
- **Ethos:** open/free data, no API keys, nothing phoned home; label speculation as
  speculation; grade evidence; never pass a generated hypothesis off as a fact.
- **Front-end:** single-file HTML, no build, no deps; escape all API text before `innerHTML`;
  straight ASCII quotes in JS (curly quotes once broke node-explorer); honor `prefers-reduced-motion`;
  animations must carry information. Check scripts with `node --check` after edits.
- **Network (cloud sessions):** the environment allowlist currently includes en.wikipedia.org
  and science APIs (PubChem, NCBI eutils/BLAST, UniProt, EBI/ChEMBL, KEGG, PDB, GBIF,
  ClinicalTrials, NIST). ConceptNet/Wikidata/OpenAlex are *not* allow-listed in-session but
  work from a normal browser. **Python stack in the cloud:** a SessionStart hook
  (`.claude/settings.json` → `scripts/install_pkgs.sh`) runs `pip install -r requirements.txt` at every
  cloud session start/resume (~1–2 s when nothing is missing); it exits at once on local machines
  (`CLAUDE_CODE_REMOTE` check). Failures print one line and point to `/tmp/install_pkgs.log`.

## Roadmap (ranked by `decide.py --demo`)
0. **Source Hunt (v0.2, Dec 2026)** — general research system: engine + 7 agents + live console; citation chains,
   text-reuse check, Wikisource/Commons, watches, Synoptic send shipped. Next (ranked with `decide.py`, Dec 2026
   review): **replay audit** (re-parse every saved response, check every field, not only title/year) → **CI** for
   all test suites → **one source rule + certainty crosswalk** across the four teams (Synoptic A–E, treasure A–E/X,
   hub statuses, Source Hunt grades, conductor labels) → full-text search inside scans / Source Hunt → Research Hub
   bridge. Later: vocabulary-across-time expansion, console catch-up (lineage view, compare, watch, send),
   Pattern Engine link, trimming overlapping agents, optional free-key connectors.
1. ~~Serendipity ranker~~ **SHIPPED** — node-explorer ranks theoretic uses by analogy strength;
   `scripts/analogy.py` is the reproducible agent-side mirror.
2. ~~"Who already solved this?"~~ **SHIPPED (beta)** — each theoretic analogy links to the literature
   at the structural intersection.
3. ~~PWA / offline-installable workshop~~ **SHIPPED** — manifest + service worker; installable, offline.
4. Provenance / data "nutrition label" + challenge button. *(backlog)*
5. More outside-the-box nodes (Wiktionary, OEIS, folklore). *(backlog)*
6. ~~Agent integration in the browser~~ **SHIPPED** — the Orchestra + browser twins + conductor hand-off brief.
   ~~Answer-back~~ **SHIPPED** — the brief carries an `Answer-back id`; the conductor ends with a
   `ube.answer/1` JSON block; pasting the reply into the Orchestra matches it by id and renders it
   (short answer, steps, sureness, experts, *where the twins were wrong*, sources). Copy/paste only:
   nothing is sent anywhere.

Released: **v0.1.0-beta**. See BETA.md for how to run/test.

## Research Hub open slots
- **Offline Etymology Engine** (the user's earlier project) not yet located — when found, load via the
  hub's Etymology → Import, or `scripts/etym.py build`. Accepts `{word, lang, etymology, relations[]}`.
- Loeb Library is copyrighted; pre-1929 volumes via Internet Archive import. Possible next: OCR for scans,
  Hebrew/Aramaic corpus (Sefaria API), Sanskrit (GRETIL), LSJ/Lewis & Short offline dictionaries.

## North star
A cross-domain **Pattern Engine**: detect the structure in any problem, find the field that
already solved its structural twin, and transfer the solution — rigorously, for anyone.
