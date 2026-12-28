# Ubiquitous System — project memory

A personal workshop of Claude Code **agents** + browser **tools** for studying
patterns (in nature, society, knowledge) and putting them to use. Built
conversationally; open-data, no-keys, privacy-first ethos throughout.

## Layout
```
.claude/agents/      the agent team (loaded by Claude Code in this repo)
tools/               self-contained browser apps (no build, no deps, open in a browser)
tools/research/      the Research Hub (multi-file, still no build; see below)
research/            the user's PRIVATE hub exports/imports + caches — git-ignored, never commit
findings/            research results the user chose to keep (PUBLIC): hub-import files + README index
docs/                design documents (e.g. unified-research-system-design.md: Synoptic + Research Hub)
scripts/             Python helpers the agents run (stack: `pip install -r requirements.txt`)
requirements.txt     the Python stack, annotated by which script/agent uses each package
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
- **Research team** (Research Hub; conductor routes to them — see "Research mode" in conductor.md):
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
  The **bridge** moves these automatically while the hub is open through `syn serve` (or `scripts/hub_bridge.py`).
  **One system:** Synoptic is the record, the Hub the workbench (`docs/unified-research-system-design.md`, plan in
  `docs/unified-research-system-plan.md`; Synoptic BRIEF.md section 14). Evidence lives in Synoptic: quote-checked
  claims, written only through `syn`.

## Tools (in `tools/`, open the file in a browser; the UI is dark-mode only, except the Research Hub,
   which follows the system's light/dark setting)
- **orchestra.html** — the agent stage. One question in; the conductor routes it (transparent keyword +
  entity scoring) to **browser twins** of the four specialists, each doing real keyless lookups:
  chemist (PubChem structure/formula/mass %/rule-of-five gauges), botanist-pharmacologist (GBIF lineage,
  ChEMBL mechanism, Europe PMC + ClinicalTrials.gov *evidence ladder*: counts, never verdicts),
  plant-visionary (curated lineage timelines + what-if sparks with a literature *novelty meter*),
  pattern-theorist (pattern-lens radar + live 1,000-shuffle null test on numbers or tracker data).
  Every animation reports real state (route width = relevance, ring = sources answered, dots = findings).
  Produces the conductor-format answer + a markdown **brief for the real conductor** (copy/paste into
  Claude Code) and a local journal (`ube.journal`). URL params: `?q=…&agent=<id>`.
- **index.html** — hub: launches the tools, lists the agents, holds a shared
  "tracked concepts" store (localStorage) with JSON export/import. No lock-in.
- **pattern-tracker.html** — log real-world data (any metrics) and surface trends, cycles,
  correlations and anomalies, each tested against a null; correlation is never called causation.
- **node-explorer.html** — pulls open knowledge nodes (Wikipedia, Wikidata, ConceptNet,
  OpenAlex) and generates **known / adjacent / theoretic** uses. Runs client-side; a
  blocked source degrades gracefully. In-session, only Wikipedia + the allow-listed science
  APIs are reachable (see Network); the rest work in the user's own browser.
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
  - `record.js` the record (Synoptic) from the Hub: `/api/` client, 📚 Send to record (files as originals, classics by
    section, texts by ¶), Send pack to record, the 📚 Record view (open a library document as `syn-<id>`), header link.
  - `tests/smoke.js` end-to-end browser check (Playwright; starts its own `syn serve` on a throwaway library).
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
- **hub.py** — Research Hub data for agents: stats | docs | text | search | xref | gaps | map | trail | data |
  requests | cooccur (hypergeometric null test of co-mention, passage + source level) on an export;
  `add node|link|step|data|doc|verdict|resolve OUT --by AGENT` writes importable additions.
- **hub_bridge.py** — starts the one system (`syn serve`: dashboard at :8765/, Hub at :8765/tools/research/), re-running
  in `synoptic/.venv` if needed; falls back to the Hub-only server on :8000 when Synoptic is absent (`--standalone`
  forces it). Its sync functions (`status`, `write_export`, `ready_files`, `claim`, `ack`, `set_research`) also run inside
  `syn serve` (`synoptic/synoptic/web/hub.py`). The sync: hub → `research/hub-export.json` (debounced on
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
1. ~~Serendipity ranker~~ **SHIPPED** — node-explorer ranks theoretic uses by analogy strength;
   `scripts/analogy.py` is the reproducible agent-side mirror.
2. ~~"Who already solved this?"~~ **SHIPPED (beta)** — each theoretic analogy links to the literature
   at the structural intersection.
3. ~~PWA / offline-installable workshop~~ **SHIPPED** — manifest + service worker; installable, offline.
4. Provenance / data "nutrition label" + challenge button. *(backlog)*
5. More outside-the-box nodes (Wiktionary, OEIS, folklore). *(backlog)*
6. ~~Agent integration in the browser~~ **SHIPPED** — the Orchestra + browser twins + conductor hand-off brief.
   Next: let the real conductor write its answer back as JSON the journal can render. *(backlog)*

Released: **v0.1.0-beta**. See BETA.md for how to run/test.

## Research Hub open slots
- **Offline Etymology Engine** (the user's earlier project) not yet located — when found, load via the
  hub's Etymology → Import, or `scripts/etym.py build`. Accepts `{word, lang, etymology, relations[]}`.
- Loeb Library is copyrighted; pre-1929 volumes via Internet Archive import. Possible next: OCR for scans,
  Hebrew/Aramaic corpus (Sefaria API), Sanskrit (GRETIL), LSJ/Lewis & Short offline dictionaries.

## North star
A cross-domain **Pattern Engine**: detect the structure in any problem, find the field that
already solved its structural twin, and transfer the solution — rigorously, for anyone.
