# Synoptic

A local research platform built on the **Synoptic Research Protocol**: put documents in a
library, extract their text (OCR for scans), and record **claims** anchored to verbatim quotes
on specific pages, linked to **entities**. Everything runs on your machine. No accounts, no API keys.

The design is in [`BRIEF.md`](BRIEF.md). The research ground rules are in [`CLAUDE.md`](CLAUDE.md).
**Status: Phase 4 (complete).** Phase 1: library + OCR, claims, entities, `syn` gateway, write hook, dashboard.
Phase 2: questions laid side by side (synopsis grid, agreement matrix, timeline, gap finder) and
writing from the dashboard. Phase 3: bibliographic metadata and citations (BibTeX, CSL-JSON),
a provenance report per question, a bridge to the Ubiquitous System's pattern engine, and
owner-approved metadata lookups. Phase 4: assisted extraction. Claude (or any extractor) proposes
quote-checked claims, and you accept or reject each one in a review queue.

## 1. Get the code

Synoptic lives in the `synoptic/` folder of the Ubiquitous System repository, on `main`:

```bash
git clone https://github.com/cjahn1986/ubiquitous-system.git
```

```bash
cd ubiquitous-system/synoptic
```

Already cloned? Run `git checkout main` and then `git pull`. If `cd ubiquitous-system/synoptic`
says "No such file or directory", you are in the wrong folder or on an old copy: pull `main` first.

## 2. Install the prerequisites

You need **Python 3.11 or newer**, its **venv** module, and **Tesseract OCR** (Tesseract is
only needed for scanned PDFs and images).

| OS | Python + venv | Tesseract |
|---|---|---|
| Ubuntu / Debian | `sudo apt install python3 python3-venv python3-full` | `sudo apt install tesseract-ocr` |
| macOS | `brew install python@3.12` | `brew install tesseract` |
| Fedora | `sudo dnf install python3` | `sudo dnf install tesseract` |
| Windows | [python.org](https://www.python.org/downloads/) installer (tick "Add to PATH") | [UB-Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki) (default folder is found automatically) |

Check them with `python3 --version` and `tesseract --version`.
For languages other than English, install the language pack (for example `tesseract-ocr-deu`)
and set `SYNOPTIC_OCR_LANG=deu`, or `eng+deu` for both.

## 3. Install Synoptic

**Linux and macOS: one command.** From the `synoptic/` folder:

```bash
bash install.sh
```

It finds Python 3.11+, creates a virtual environment in `synoptic/.venv`, installs Synoptic
into it (with the test suite and the pattern engine; add `--minimal` to skip numpy/scipy/networkx),
checks for Tesseract and creates your library. Add `--check` to run the acceptance check too.
Running it again is safe. Then, in every new terminal:

```bash
source .venv/bin/activate
```

**Why a virtual environment?** Ubuntu 23.04+, Debian 12+ and recent Fedora and Homebrew Pythons
refuse `pip install` into the system Python with `error: externally-managed-environment` (PEP 668).
Do not use `--break-system-packages`; install into a venv instead. If `python3 -m venv` fails
with "ensurepip is not available", install `python3-venv` (table above). `Command 'syn' not found`
means the venv is not active: run `source .venv/bin/activate`, or call `.venv/bin/syn` directly.

**By hand (and on Windows).** From the `synoptic/` folder:

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate          # Windows: .venv\Scripts\activate
```

```bash
python -m pip install -e ".[dev,patterns]"
```

Leave out `,patterns` if you do not need `syn patterns` (it runs the repo's `scripts/patterns.py`
and `scripts/analogy.py` and needs numpy, scipy and networkx).

```bash
syn init
```

```bash
syn check
```

`syn check` runs the full Phase 1–4 checks in a throwaway folder and prints a PASS/FAIL table.
A step that needs an optional package you have not installed (the pattern engine) shows SKIP, not FAIL.
An existing Phase 1, 2 or 3 database is upgraded automatically the next time you run any `syn` command.
Your real library lives in `synoptic/data/`. Set `SYNOPTIC_HOME` to keep it somewhere else.

## 4. Use it

```bash
syn add path/to/paper.pdf --title "Title" --authors "Surname, A." --year 1998
syn search "mandrake surgery"
syn show 1 --page 4
syn claim add --doc 1 --page 4 --quote "exact words from the page" \
    --statement "What the source asserts, in your words" --kind assertion --grade C \
    --entity "Mandrake:organism:subject" --entity "Dioscorides:person"
syn claim link 7 3 --stance contradicts --note "dose vs effect"
syn claim supersede 3 --by 9 --reason "better reading of p.4"
syn claims --entity Mandrake
syn log
```

Add `--json` to any command for machine-readable output, and `--help` to any command for its options.

### Questions (Phase 2)

```bash
syn question add "Was mandrake used as a surgical anaesthetic?" \
    --aspect "Effect on pain" --aspect "Dose" --aspect "Who reported it" --terms "mandrake OR mandragora"
syn question include 1 3 7 12 --aspect "Effect on pain" --note "core evidence"
syn question exclude 1 12 --reason "about a different plant"
syn question show 1     # synopsis grid, agreement/contradiction matrix, timeline
syn question gaps 1     # empty or single-source aspects, weak evidence, uncompared sources, unused documents
```

### Citations, provenance and the pattern engine (Phase 3)

```bash
syn doc set 1 --authors "Anon" --year 1612 --doi 10.1234/abcd --type manuscript --citekey ledger1612
syn cite --question 1 -o refs.bib          # BibTeX (or --format csl-json); whole library if no --question/--doc
syn provenance 1 -o report.md              # evidence profile, every claim with [@key, p. N] and its quote,
                                           # gaps, sources used and NOT used, audit trail
pandoc report.md --citeproc --bibliography refs.bib -o report.html
syn export graph --of entities -o graph.txt                # edgelist for scripts/patterns.py
syn export graph --question 1 --of sources --format graphml -o sources.graphml   # Gephi / yEd
syn patterns network                       # hub test against a random-graph null (with small-sample caution)
syn patterns analogy Mandrake              # rank entities that never share a claim with it (hypotheses only)
```

Authors are written `Family, Given; Family, Given`. A single word (`Dioscorides`) or a
`{Braced Name}` stays whole. Citation keys are stable: one you set wins; otherwise
author + year + first title word, with a/b suffixes when two documents would collide.
The JSON graph is networkx node-link data with a `links` key (networkx 3.4+: `node_link_graph(data, edges="links")`).

**Looking up metadata online** is the only thing Synoptic sends off your machine, and only when you run it:

```bash
syn lookup 2 --doi 10.7717/peerj.4375               # Crossref (falls back to OpenAlex); dry run
syn lookup 2 --pmid 29456894 --fill-only --apply    # PubMed; only fill empty fields, then save
syn lookup 2 --title "The state of OA"              # OpenAlex title search: lists candidates
syn lookup 2 --title "The state of OA" --pick 1 --only doi,year --apply
```

Before sending, it prints the host and the exact identifier or title it will send. Nothing from
your documents' text is sent. It shows the proposed changes against what is stored, and writes
only with `--apply`, through the gateway, recording the source (`crossref`, `openalex`, `pubmed`)
in the audit log. The User-Agent is generic. Set `SYNOPTIC_CONTACT` to an email address only if
you want Crossref's "polite pool" and NCBI to be able to contact you.

### Assisted extraction (Phase 4)

Claude proposes; you decide. A proposal is checked against its page like a claim, but it is not a
claim (not in any synopsis, citation, graph or report) until someone other than its proposer accepts it.

```bash
syn extract 2 --pages 1-5 --question 1 -o sheet.md   # worksheet: rules, page texts, existing claims, JSON template
# ...Claude (or another extractor) fills in the JSON template from sheet.md...
syn propose import proposals.json --actor claude     # each item: stored, flagged, duplicate or refused
syn proposals                                        # the queue, with flags (overlaps a claim, quote rejected before)
syn propose show 4                                   # the quote in its page context, rationale, entities
syn propose accept 4 --grade D                       # becomes a claim; your edits are recorded as [proposed, accepted]
syn propose reject 5 --reason "not what the page says"
syn propose stats                                    # refusals, acceptances, edits and rejections per extractor and batch
```

In Claude Code, just ask: "extract claims from document 2, pages 1-5, for question 1". Claude
writes the worksheet, fills it in and imports it as `claude`. No API key is involved. Claude cannot
accept its own proposals, and the hook asks you before any `syn propose accept` or `reject` runs.
Decisions are final; to try again, propose again.

## 5. The dashboard

```bash
syn serve --open
```

This opens <http://127.0.0.1:8765/>, on your machine only. The screens are:
- **Library**: documents, full-text search, a research-note form, BibTeX/CSL-JSON downloads for the
  whole library, and a page viewer that highlights the quotes claims are anchored to. Each
  document page shows its citation key and has an *Edit bibliographic metadata* form. On a page, **select text** to fill the quote of the *Add a claim*
  form; the gateway checks the quote before anything is saved.
- **Claims**: filter by kind, grade, status, document or entity. Contradictions have a red edge.
  Click a claim number to link, include, supersede or retract it.
- **Entities**: each entity with its claims grouped by kind and the entities it appears with; add entities and aliases.
- **Questions**: open a question; its page shows the synopsis grid, the agreement/contradiction
  matrix, the gaps and the timeline, with forms to add aspects, include candidate claims and exclude claims,
  and downloads: the provenance report (Markdown, JSON), the references (BibTeX, CSL-JSON) and the
  entity, claim and source graphs (edgelist, JSON, GraphML).
- **Review** (with the pending count in the navigation): proposals grouped by document and page, each with
  the quote highlighted in context, the rationale and its flags; *Accept* (statement, kind, grade, entities,
  question and aspect editable) and *Reject* (reason required), bulk decisions for selected proposals, decided
  proposals by status, and a table of how each extractor is doing. The page viewer marks pending proposals with
  a dashed underline, apart from claims.
- **Audit log**: every write that went through the gateway.
- **Workbench ↗**: the Ubiquitous System's Research Hub, served from the same address at
  <http://127.0.0.1:8765/tools/research/> (when Synoptic runs inside the repository). There you explore, read
  the classics, map ideas and work with the agents; **📚 Send to record** keeps a source here as evidence
  (classical texts by section, so claims cite `B31` or `424a24` instead of a page number), and **📚 The record**
  opens this library in the Hub's reader and translation matrix. See BRIEF.md section 14.

Writes from the dashboard are recorded under your username (or `syn serve --actor NAME`).
Online lookups are not offered in the dashboard; they stay an explicit `syn lookup` command.
Use `syn serve --read-only` for a view with no forms. Stop it with Ctrl+C.

## How the protocol is enforced

| Rule | Enforcement |
|---|---|
| Claims are anchored | the gateway rejects a quote that is not on the cited page |
| All writes go through `syn` | raw SQL writes fail (`no such function: syn_gateway`). The Claude Code hook in `hooks/` also blocks direct database writes |
| Never erase | SQLite triggers refuse every DELETE and any change to a claim's content |
| Everything is logged | an append-only `audit_log`, written in the same transaction as each change |
| Nothing leaves the machine unasked | only `syn lookup` goes online, sends just the identifier or title, and says so first. In Claude Code, the hook makes Claude ask you before every `syn lookup` |
| Claude proposes, you decide | proposals are quote-checked and stay pending; the proposer cannot accept its own; refusals are counted; the hook asks you before `syn propose accept/reject` |
| Dashboard writes are deliberate | each request must name this machine as its host, and each form carries a per-session token, so other websites cannot write to your library |

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `SYNOPTIC_HOME` | `synoptic/data` | where the database and library files live |
| `SYNOPTIC_ACTOR` | your username | who the audit log records (`--actor` overrides it) |
| `SYNOPTIC_TESSERACT` | found on PATH | full path to the tesseract executable |
| `SYNOPTIC_OCR_LANG` | `eng` | Tesseract language(s) |
| `SYNOPTIC_SCRIPTS` | `../scripts` | where `patterns.py` and `analogy.py` live (for `syn patterns`) |
| `SYNOPTIC_CONTACT` | unset | optional email sent with lookups (Crossref polite pool, NCBI) |
| `SYNOPTIC_CROSSREF_URL`, `SYNOPTIC_OPENALEX_URL`, `SYNOPTIC_PUBMED_URL` | the public APIs | point lookups at a mirror or a local stand-in |
