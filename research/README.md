# Source Hunt: a research system that finds real sources, oldest first

Source Hunt finds source material on any topic: books, scans, journal articles, theses,
technical reports, newspapers, maps, images, audio, video, datasets and software. It asks a
dozen open archives and indexes at once, shows the search live, and then lays out what it found
**from the oldest known year to the present**. Rare and rarely cited material is lifted up,
and every item comes with the evidence to check that it is real.

## The three primary directives, and how the code enforces them

| Directive | What it means | Where it lives in the code |
|---|---|---|
| ③ **Never fabricate** (absolute) | Only something the engine fetched itself can be a source. | `core.Run.add_record` refuses any record whose saved raw response is missing, or does not contain its title. No command accepts a typed-in title. `add-url` takes the title **from the fetched page**. Suggestions are kept as **leads**, never counted. `audit` re-hashes every saved response and re-finds every record. |
| ① **Oldest first** | Find the earliest version; read the history forward. | Every connector that can sort by date runs an **oldest-first pass** before the relevance pass, with an exact-phrase query where the API supports one. Witnesses of the same work are clustered, and the earliest is marked. Reports and the console run oldest → newest. The Analysis tab surfaces old vocabulary for the next hunt. |
| ② **Obscure first** | Lift rare, rarely used, rarely cited material. | A 0-100 **rare score** with its parts shown: 45% rarely cited or used, 20% few independent sources, 20% grey literature or non-text, 15% not English. There is a "Rare finds" view. Grey-literature connectors (OSTI, NASA NTRS, Zenodo, DataCite) are included. Text matching keeps letters of every script, so Greek, Cyrillic, CJK and accented titles are never dropped. |

## Quick start

All you need is Python 3.9+. There are no packages to install and no API keys.

```bash
python3 scripts/sourcehunt.py hunt "phlogiston" --also "phlogistique"
```

```bash
python3 scripts/sourcehunt.py serve
```

Then open <http://127.0.0.1:8777>. That's the live console: type a topic, press **Hunt**, and watch.

## The console (`tools/source-hunt.html`)

**While it runs:**
- one lane per source: requests answered, records, latency, and failures, all shown live;
- an event stream of every request, record, rejection and check;
- records landing on a timeline as they arrive.

**Afterwards, six tabs:**
1. **① Oldest first:** the earliest version of each work. Filter by kind, grade or text. Untick
   "on-topic only" to see full-text mentions (some key sources hide there).
2. **Timeline:** one row per kind of material. Dot size is the rare score; the ring shows the grade.
3. **② Rare finds:** sorted by rare score, with its parts.
4. **③ Verification ledger:**
   - grades;
   - every check run;
   - flagged items;
   - what the never-fabricate gate rejected;
   - leads;
   - how to audit.
5. **Analysis:**
   - works per decade;
   - kinds and languages;
   - what each source uniquely found;
   - **words recurring in the oldest titles** (click one to add it as another wording);
   - recurring people (click one to hunt them).
6. **Export & hand-off:** CSV, BibTeX, run.json, and a **brief for the research lead** to paste into Claude Code.

**Click any record** for its full evidence:
- identifiers, with resolver links;
- the exact public request URL and the source's raw answer;
- each check with a link to repeat it;
- the other witnesses of the same work;
- "hunt this author" and "hunt this title" buttons.

Opened as a plain file, the page is an offline viewer: drop any `run.json` on it.

## The agent team (Claude Code, `.claude/agents/`)

| Agent | Job |
|---|---|
| `research-lead` | Frames the question and the vocabulary across time, runs hunts, sends work to the specialists, builds the oldest-first picture, and hands evidence to Synoptic. Start here: `claude --agent research-lead`. |
| `archive-diver` | Pushes the timeline back: scans, early print, national libraries, newspapers, old spellings and former names. |
| `scholar-tracker` | The scholarly record; follows citation chains back to where an idea entered the literature. |
| `obscurity-hunter` | Grey literature, theses, reports, datasets, non-English and uncited material. |
| `media-archivist` | Images, maps, audio, video; who holds the original, and whether an item is the original or a copy. |
| `origin-tracer` | The earliest attestation of a claim, quote or story, and who copied whom. |
| `fidelity-auditor` | Read-only quality control for reality: integrity, identity, dates, copying, generated or faked material. |

All of them follow [`PROTOCOL.md`](PROTOCOL.md). The skill `.claude/skills/source-hunt` holds the command reference.

## Verification grades

| Grade | Meaning |
|---|---|
| verified | independent registry or library + 2+ independent source families |
| corroborated | 2+ independent source families |
| registered | independent registry or library only |
| single-source | only its own source vouches for it (still a real, saved response) |
| flagged | a check failed: retracted, registry disagrees, impossible date |

**The checks:**
- the record is inside its saved response;
- independent source families;
- the DOI is registered (doi.org);
- the title and year match the Crossref or DataCite record;
- HathiTrust library holding;
- a Wayback archived copy;
- retraction notices;
- date sanity;
- editions span;
- on-topic.

Every check stores a `recheck` URL, so anyone can repeat it from outside.

## Connectors (built in, keyless)

| Connector | What it covers |
|---|---|
| OpenAlex | scholarly works, citations, retractions |
| Crossref | DOIs back to 1665 |
| Europe PMC | life sciences back to the 1700s |
| arXiv | preprints |
| DataCite | datasets, theses, grey literature |
| Zenodo | open repository |
| DOAJ | open-access journal articles |
| Internet Archive | scans, audio, video, software |
| Open Library | editions and first-publication years |
| OSTI | US government reports, theses, patents |
| NASA NTRS | reports from 1917 |
| Europeana | European heritage: texts, images, sound, video; uses its published public demo key |

`research/registry.json` lists 34 further archives with search links and how reachable each is.
Examples: Gallica, HathiTrust full text, Chronicling America, Trove, Papers Past, Delpher, MDZ,
e-rara, Polona, Persée, BHL, Wikisource, Commons, WorldCat, national archives, patents.

## Known limits (honest)

- **Indexes, not reading.** The engine finds and verifies sources. Reading them, confirming
  dates from the imprint, and drawing conclusions is the agents' job (and yours).
- **Catalogue years can mislead.** They may be reprint or scan dates; the protocol says to
  confirm from the scan. A very old date on a full-text match may come from bound-in later material.
- **Only so many results per source.** A hunt takes a sample from each source (default 25 per
  pass), not every record. Narrow with `--before`, `--after` and better wordings.
- **The rare score is a heuristic.** It is transparent, but it isn't a measure of value.
- **Some archives are blocked from the cloud environment** (Gallica, Library of Congress,
  HathiTrust full text, Wikimedia APIs at times). They work from your own browser; the
  agents give you the links.
- **Runs stay local.** They are saved in `research/runs/`, which git ignores.
