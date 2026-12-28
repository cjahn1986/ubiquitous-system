# Source Hunt: a research system that finds real sources, oldest first

Source Hunt finds source material on any topic: books, scans, journal articles, theses,
technical reports, newspapers, maps, images, audio, video, datasets and software. It asks a
14 open archives and indexes at once, shows the search live, and then lays out what it found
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

## Beyond the hunt (command line)

| Command | What it does |
|---|---|
| `chain RUN START [--forward] [--depth 2] [--per 10]` | Walks **citation chains** from a work: back through its references (oldest first) toward where the idea entered the literature, and with `--forward` to the works that cite it. START is a record uid, a DOI, an OpenAlex id (`W123`) or `pmid:N`. Every work on the way passes the same gate; links are saved as `edges` in run.json. A chain that stops is where the *index* runs out (older works cite in prose and footnotes), not where the idea began. |
| `compare RUN A B` | **Shared wording** between two texts: record uids (their summaries), files, or URLs (fetched and saved). Shows 5-word overlap both ways, the shared passages, and which text is older. The earlier text is a candidate source, not proof: both may copy a third. |
| `watch add NAME "query" [...]` · `watch run NAME \| --all` · `watch list` · `watch rm NAME` | **Saved hunts** that re-run and report what changed: new works, works that dropped out, whether the **earliest year moved back**, new rare finds (`watch-diff.md` in the new run). Schedule with cron on your machine. Watches live in `research/watches.json` (private). |
| `send RUN UID... [--download] [--dry-run]` | Puts sources into **Synoptic** through its own gateway (`syn add`): a *source card* (the catalogue record, provenance and checks) and, with `--download`, the open full-text PDF or text (saved by sha256 like every response). Quotes anchored to a card support "the catalogue says"; to the file, "the work says". Needs `syn init` once. |

During verification, a **text reuse** check also compares the summaries of every pair of *different*
works in a run and warns when one shares substantial wording with another (copying, duplicate
deposits, or a common source).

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
| Wikisource | transcribed public-domain texts (English plus the query's script; more with `SOURCEHUNT_WIKI_LANGS=en,fr,de,la`). Its search cannot sort by date, so a year is known only when the page title carries one |
| Wikimedia Commons | images, scans, maps, audio, video with their date fields. Commons is a host, not the original holder: follow each file's Source field. *Not yet tested live: Commons refuses the cloud session's address.* |

`research/registry.json` lists 34 further archives with search links and how reachable each is.
Examples: Gallica, HathiTrust full text, Chronicling America, Trove, Papers Past, Delpher, MDZ,
e-rara, Polona, Persée, BHL, WorldCat, national archives, patents.

When a server says "too many requests" and names a wait (`Retry-After`), the engine waits that
long (up to 45 s) and holds back every other request to that host meanwhile.

## Known limits (honest)

- **Indexes, not reading.** The engine finds and verifies sources. Reading them, confirming
  dates from the imprint, and drawing conclusions is the agents' job (and yours).
- **Catalogue years can mislead.** They may be reprint or scan dates; the protocol says to
  confirm from the scan. A very old date on a full-text match may come from bound-in later material.
- **Only so many results per source.** A hunt takes a sample from each source (default 25 per
  pass), not every record. Narrow with `--before`, `--after` and better wordings.
- **The rare score is a heuristic.** It is transparent, but it isn't a measure of value.
- **"On topic" means the words, not the meaning.** A 1981 report on how metals solidify counts as
  on-topic for "phlogiston" because it names a "phlogiston formulation". Read before relying.
- **The audit checks titles and years, not every field.** It re-hashes every saved response and
  re-finds each record's title and year in it. Links, identifiers and authors are not yet
  re-derived (planned: a replay audit that re-parses every saved response).
- **Only web addresses are fetched.** `file://` and other schemes are refused, so a record's link
  can never make the engine read a file on your computer.
- **Some archives are blocked from the cloud environment** (Gallica, Library of Congress,
  HathiTrust full text, Wikimedia APIs at times). They work from your own browser; the
  agents give you the links.
- **Runs stay local.** They are saved in `research/runs/`, which git ignores.
