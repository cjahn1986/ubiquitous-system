# BRIEF — Synoptic: a local research platform

> **Status: DRAFT proposal written by Claude (2026-12-07) at the owner's request.**
> The original BRIEF.md was not available. Everything below is a proposal; edit freely.
> Nothing here is binding until the owner approves it.

## 1. What it is

**Synoptic** is a local-first research platform. You put documents in a library
(PDFs, scans, images, text). The platform extracts their text, using OCR where needed.
You and Claude then record **claims** (what a source asserts) and **entities** (the people,
places, substances, concepts, events and works the claims are about). Every claim is
anchored to a verbatim quote on a specific page, so it can always be checked against the source.

"Synoptic" means *seen together*. The end goal (Phase 2+) is to lay many sources side by
side on one question and see where they agree, conflict, or are silent.

Everything runs on the owner's own machine. No accounts, no API keys, nothing phoned home.

## 2. The Synoptic Research Protocol (SRP)

The protocol is the method. The software exists to enforce it.

1. **Ingest:** a document enters the library once. It is identified by the SHA-256 of
   its bytes, and its text is extracted page by page (text layer first, OCR as fallback).
2. **Anchor:** a claim exists only with a source, a page and a verbatim quote that is
   actually found on that page. The quote check is whitespace- and case-tolerant, and
   tolerant of OCR hyphenation.
3. **Attribute:** keep apart what the *source says* (`assertion`), what *we infer*
   (`interpretation`), and what *we speculate* (`hypothesis`). Each claim has exactly one kind.
4. **Grade:** each claim carries an evidence grade (A–E, below) and a stance toward any
   claim it relates to (`supports`, `contradicts`, `qualifies`, `duplicates`).
5. **Link:** claims mention entities. Entities are de-duplicated with aliases.
6. **Never erase:** claims are not deleted or overwritten. They are superseded or
   retracted, with a reason, and the history stays queryable.
7. **Log:** every write goes through one gateway (`syn`) and is recorded in an
   append-only audit log.

### Evidence grades
| Grade | Meaning |
|---|---|
| A | Direct, replicated or primary-measurement evidence |
| B | A single direct study, or a primary document / eyewitness record |
| C | Secondary report, review or credible expert opinion |
| D | Anecdote, tradition, single unverified report |
| E | Speculative, untested, or source of unknown reliability |

Grades rate *evidence*, not *orthodoxy*. A heterodox claim with strong evidence gets
a high grade. A mainstream claim that only rests on authority gets a low one.

## 3. Research ground rules
*(copied word for word into `synoptic/CLAUDE.md`)*

1. **No claim without an anchor.** Every claim cites a library document, a page and a
   verbatim quote. If it can't be anchored, it is not a claim: write it down as a
   `hypothesis` anchored to the note or document that prompted it, or leave it out.
2. **Quote, don't paraphrase, in the anchor.** The quote must be found on the cited
   page; the gateway checks this. Paraphrase belongs in the claim's `statement`.
3. **Keep the three kinds apart.** `assertion` = the source says it. `interpretation` = we
   read it that way. `hypothesis` = we wonder whether. Never promote one to another
   without new evidence.
4. **Grade the evidence, not the reputation.** Apply grades A–E as defined. No viewpoint
   is off-limits. Fringe, heterodox and mainstream sources enter the library on equal
   terms and are judged by the same standard.
5. **Contradictions are data.** Record conflicts as linked claims with stance
   `contradicts`. Do not resolve them by deleting either side.
6. **Never erase.** Supersede or retract with a reason. Do not delete.
7. **All writes go through `syn`.** Never write to `synoptic.db` directly (no raw SQL
   writes, no editing the file). A hook enforces this.
8. **Say what you used.** When reporting research, name which library documents, tools
   and outside sources were used, and which were available but not used.
9. **Local and private.** Documents stay on this machine. Do not upload library content to
   outside services without the owner's explicit OK.

## 4. Architecture

```
synoptic/
  BRIEF.md            this file
  CLAUDE.md           research ground rules + dev notes (for Claude Code)
  pyproject.toml      package "synoptic", console script "syn"
  synoptic/           Python package
    db.py             schema, migrations, connection
    gateway.py        the ONLY write path (validation, quote check, audit log)
    library.py        ingest, hashing, text extraction, OCR
    ocr.py            Tesseract wrapper (system binary via subprocess)
    cli.py            `syn` command-line interface
    web/              dashboard (Python standard-library HTTP server, no JS framework)
  hooks/
    guard_db_write.py Claude Code PreToolUse hook
  .claude/settings.json  registers the hook
  tests/
  data/               (git-ignored) synoptic.db + library/ files
```

- **Language:** Python 3.11+. **Database:** SQLite (one file, with FTS5 for full-text search).
- **Dependencies:** `pypdf` (PDF text layer) and `pypdfium2` (render PDF pages for OCR).
  Both are pip wheels with no system libraries needed. Tesseract OCR is the only system
  install. The dashboard uses the standard library only.
- **Data location:** `$SYNOPTIC_HOME`, default `synoptic/data/`.

## 5. Database schema (Phase 1)

- `documents`: id, sha256 (unique), title, authors, year, kind (pdf/image/text),
  original_name, stored_path, pages, added_at, notes
- `pages`: document_id, page_no, text, method (`text`|`ocr`), ocr_confidence. PK (document_id, page_no)
- `pages_fts`: FTS5 index over page text
- `entities`: id, name, type (person/place/organization/substance/organism/concept/event/work/other),
  description, created_at; unique (name, type)
- `entity_aliases`: entity_id, alias
- `claims`: id, statement, kind (assertion/interpretation/hypothesis), grade (A–E),
  document_id, page_no, quote, status (active/superseded/retracted),
  superseded_by, status_reason, created_at, created_by
- `claim_entities`: claim_id, entity_id, role (subject/object/mentioned)
- `claim_links`: from_claim, to_claim, stance (supports/contradicts/qualifies/duplicates), note
- `audit_log`: id, ts, actor, action, target_table, target_id, payload (JSON). Append-only,
  enforced by SQLite triggers that reject UPDATE and DELETE.
- Triggers also reject DELETE on `claims` and `documents`.
- `meta`: schema_version

## 6. The `syn` gateway

A single CLI. Write commands go through `gateway.py`, which validates input, runs the quote
check and writes the audit log in one transaction. Output is human-readable, or JSON with `--json`.

| Command | Does |
|---|---|
| `syn init` | create the database and library folder |
| `syn add FILE [--title --authors --year]` | ingest + extract text/OCR; duplicate files are detected by hash |
| `syn docs` / `syn show DOC_ID [--page N]` | list documents / show metadata or a page's text |
| `syn search "query"` | full-text search across pages |
| `syn claim add --doc D --page P --quote "…" --statement "…" --kind K --grade G [--entity NAME:TYPE[:ROLE]]…` | add an anchored claim |
| `syn claim link A B --stance S [--note]` | relate two claims |
| `syn claim supersede A --by B --reason` / `syn claim retract A --reason` | never-erase lifecycle |
| `syn claims [--doc --entity --kind --grade --status]` | list claims |
| `syn entity add NAME --type T [--alias …]` / `syn entities` / `syn entity show ID` | entities |
| `syn log [--limit]` | read the audit log |
| `syn serve [--port 8765]` | start the dashboard on 127.0.0.1 |
| `syn check` | run the Phase 1 check (section 9) |

## 7. Database-write hook

`hooks/guard_db_write.py` is a Claude Code **PreToolUse** hook, registered in
`synoptic/.claude/settings.json`. It blocks, with an explanation pointing to `syn`:
- Write/Edit/MultiEdit/NotebookEdit tool calls on any `*.db`, `*.db-wal` or `*.db-journal` file under the data folder;
- Bash commands that open `synoptic.db` with `sqlite3`, or that run SQL writes
  (INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/REPLACE/VACUUM) against it, or that `rm`/`mv`/`cp`/redirect onto it.

Read-only `sqlite3` SELECTs, and anything that calls `syn`, are allowed. The hook is a
guard rail for Claude, not a security boundary. The SQLite triggers are the second layer.

## 8. Dashboard screens (Phase 1)

Served by `syn serve`, read-only in Phase 1. It is plain HTML, works offline, and has no external assets.
- **Library:** document table (title, authors, year, pages, OCR'd pages, claim count),
  full-text search box, document page viewer showing each page's text and how it was extracted.
- **Claims:** filterable table (kind, grade, status, document, entity) showing each statement,
  its quote, source and page (linked to the page viewer), linked entities and related claims
  with stance. Contradictions are highlighted.
- **Entities:** list with type and claim counts. Each entity page shows its aliases, its claims
  grouped by kind, and the entities that appear in the same claims.

## 9. Phase 1 check

`syn check` (also `python -m pytest`) must pass all of the following:
1. Python ≥ 3.11 and Tesseract are found. Report their versions.
2. The full test suite passes.
3. End-to-end in a temporary `SYNOPTIC_HOME`:
   a. ingest a text-layer PDF → pages extracted with method `text`;
   b. ingest a scanned image (generated with text) → OCR recovers the expected words, method `ocr`;
   c. re-ingesting the same file is detected as a duplicate;
   d. a claim with a correct quote is accepted; a claim with a quote that is not on the page is **rejected**;
   e. supersede and retract work; a raw `DELETE FROM claims` is rejected by the triggers;
   f. every write appears in `audit_log`; the audit log rejects UPDATE/DELETE;
   g. the hook blocks a direct `sqlite3 synoptic.db "INSERT …"` and a Write to the db file,
      and allows `syn claims` and a read-only SELECT;
   h. the dashboard's `/library`, `/claims` and `/entities` return HTTP 200 and show the ingested data.
4. Print a PASS/FAIL table.

## 10. Later phases (not built in Phase 1)

- **Phase 2 — Synopsis:** specified in section 11.
- **Phase 3 — Bridge and provenance:** specified in section 12.
- **Phase 4 — Assisted extraction:** specified in section 13.

## 11. Phase 2 — Synopsis (specification)

*Drafted by Claude on 2026-12-08 when the owner started Phase 2.*

### Concepts
- **Question:** a research question with a title, a description and optional search terms
  (an FTS query the gap finder uses to look for unused documents).
- **Aspect:** one facet of a question (for example "effect", "dose", "who reported it"). Each
  question has zero or more aspects, in order.
- **Inclusion:** a claim pulled into a question, optionally under one aspect, with a note.
  Inclusions are never deleted: a claim is *excluded* with a reason and can be included again.
  Only active claims can be included. A superseded claim points to its replacement.

### Schema (v2, migrated automatically from v1)
- `questions`: id, title, description, search_terms, created_at, created_by
- `question_aspects`: id, question_id, label (unique per question, ignoring case), description, position
- `question_claims`: question_id, claim_id, aspect_id, note, status (included/excluded),
  status_reason, added_at, added_by. PK (question_id, claim_id)
- The same protections as Phase 1 apply: writes only through the gateway, no DELETE, audited.

### Views
1. **Synopsis grid:** aspects (rows, plus an "unassigned" row) × sources (columns, ordered by
   year). Each cell lists that source's claims on that aspect, with kind, grade and stance marks.
2. **Agreement/contradiction matrix:** source × source. Each cell counts the supports /
   contradicts / qualifies / duplicates links between the two sources' claims in the question.
3. **Timeline:** included claims grouped by source year (undated sources last).
4. **Gap finder** lists:
   - aspects with no claims;
   - aspects resting on a single source;
   - aspects with no claim graded A–C;
   - aspects with no assertion (only interpretations or hypotheses);
   - aspects with claims from two or more sources but no links between them (not yet compared);
   - recorded contradictions between active claims;
   - included claims with no aspect;
   - library documents that match the search terms but contribute no claims.

### `syn` commands
| Command | Does |
|---|---|
| `syn question add "TITLE" [--description] [--terms "fts query"] [--aspect LABEL]…` | open a question |
| `syn question aspect Q LABEL [--description]` | add an aspect |
| `syn question include Q CLAIM… [--aspect LABEL] [--note]` | include claims (or move them to an aspect, or re-include them) |
| `syn question exclude Q CLAIM --reason` | exclude a claim (it stays on record) |
| `syn questions` / `syn question show Q` / `syn question gaps Q` | list questions / grid, matrix and timeline / gap report |

### Dashboard writing
- New screens: **Questions** (list + new-question form) and **Question** (grid, matrix,
  timeline, gaps, and forms for aspects, inclusions and exclusions).
- The page viewer gets an **Add claim** form. Selecting text on the page fills the quote. The
  claim can be included in a question straight away.
- The claims and entity screens get forms to link, supersede and retract claims, and to add entities.
- Every write goes through the gateway, under the actor `$SYNOPTIC_ACTOR` / username or `syn serve --actor`.
- **Safety:** every request must carry a local `Host` header (this blocks DNS rebinding), and every
  POST must carry the server's random per-session token (this blocks cross-site forms).
  `syn serve --read-only` hides the forms and refuses every POST.
- A write the gateway rejects (for example a fabricated quote) shows an error page with the
  submitted values, and nothing is written.

### Phase 2 check (`syn check`, steps 4a–4h)
a. a Phase 1 (v1) database migrates to v2 with its data intact;
b. a question with aspects is created; active claims are included; including a retracted claim is
   rejected; exclusion keeps the row and can be undone;
c. the grid puts every claim in the right aspect × source cell;
d. the matrix counts the contradiction between the two sources;
e. the timeline orders sources by year, undated last;
f. the gap finder reports an empty aspect, a single-source aspect and an unused matching document;
g. dashboard writes: a POST with the token adds an audited claim; a POST without the token or
   with a foreign Host is refused (403); a fabricated quote gets 400 and nothing is written; a
   read-only server refuses POSTs;
h. the question screen shows the grid, matrix, timeline and gaps.

## 12. Phase 3 — Bridge and provenance (specification)

*Drafted by Claude on 2026-12-09 when the owner started Phase 3.*

### Bibliographic metadata (schema v3, migrated automatically)
- New `documents` columns: `doi`, `pmid`, `url`, `container` (journal/book/site), `publisher`,
  `volume`, `issue`, `page_range`, `csl_type` (a CSL type such as `article-journal`, `book`,
  `chapter`, `manuscript`), `citekey` (unique when set).
- `syn doc set DOC --field value…` edits title, authors, year and the fields above through the
  gateway. The DOI, URL, year, CSL type and citekey are validated. The audit log records every
  change as `[old, new]`, plus where it came from (`manual`, `crossref`, `openalex`, `pubmed`).
- Authors are written `Family, Given; Family, Given`. A single word (e.g. `Dioscorides`) or a
  `{Braced Name}` is kept whole as a literal name.

### Citations
- **Citation keys** are stable. An explicitly set `citekey` wins. Otherwise the key is first-author
  family + year + first significant title word (e.g. `anon1612mandrake`), ASCII-only, with
  a/b/c suffixes in document order when two documents would collide.
- `syn cite [--question Q | --doc D…] [--format bibtex|csl-json] [--include-notes] [-o FILE]`.
  With no selection it exports the whole library. Research notes are left out unless asked.
  BibTeX escapes special characters and protects title capitalization. CSL-JSON works with
  Zotero, Pandoc and citeproc.

### Provenance report ("nutrition label")
- `syn provenance Q [--format md|json] [-o FILE]` covers one question:
  - an evidence profile (claims by kind × grade; supports and contradicts link counts);
  - every included claim grouped by aspect, with its statement, verbatim quote, kind, grade,
    Pandoc citation `[@key, p. N]`, who added it and when, and its links;
  - the open gaps (from the gap finder);
  - the sources used, with full references;
  - the library documents **not** used (ground rule 8);
  - the audit trail of the claims and inclusions involved.

### Pattern-engine bridge (to the Ubiquitous System's `scripts/`)
- `syn export graph [--question Q] [--of entities|claims|sources] [--format edgelist|json|graphml]`:
  - `entities`: entities as nodes, linked when they appear in the same active claim
    (weight = shared claims);
  - `claims`: claims as nodes, `claim_links` as edges with their stance;
  - `sources`: documents as nodes, linked when their claims are linked (weights per stance).
  - `edgelist` is what `patterns.py network` reads: one `E12 E40 weight` line per edge, with
    `# E12 = Mandrake (organism)` legend comments. `json` is networkx node-link data (key `links`;
    networkx 3.4+ reads it with `edges="links"`); `graphml` is for Gephi and yEd.
- `syn patterns network|powerlaw [--question Q] [--of …]` runs the repo's `scripts/patterns.py`
  on the export (the degree sequence, for `powerlaw`) and adds a caution when the graph is too
  small for the null comparison to mean much (fewer than 30 nodes).
- `syn patterns analogy ENTITY [--question Q] [--prop TEXT]` builds an `analogy.py` input:
  - the concept is the entity;
  - the mechanism is its assertions' wording, or `--prop`;
  - the candidates are other entities that **never** share a claim with it.

  The literature signals `analogy.py` expects are replaced by labelled local proxies:
  - `oa_score` = word overlap between the two entities' claim statements;
  - `oa_level` = 3 when the entity types differ, else 1;
  - `sources` = the number of documents about the candidate.

  The output is a ranked list of hypotheses to test, never findings.
- `syn export analogy ENTITY` writes that JSON without running it. Scripts are found in
  `../scripts` or `$SYNOPTIC_SCRIPTS`. A missing script or package is reported with the
  install command and is not an error in `syn check` (it is skipped).

### Outside metadata lookups (only with the owner's OK)
- `syn lookup DOC (--doi X | --pmid N | --title "…") [--source crossref|openalex] [--pick N] [--apply]`
  - It first prints the host and the exact identifier or title that will be sent. Nothing from the
    documents' text is ever sent.
  - It shows the proposed metadata as a diff against what is stored.
  - It writes only with `--apply`, through the gateway, with the source recorded in the audit log.
  - DOI → Crossref (or OpenAlex). PMID → PubMed E-utilities. Title → OpenAlex search, which
    lists candidates; `--pick N` chooses one.
  - The generic User-Agent carries no personal details. `SYNOPTIC_CONTACT` may add a contact
    address for Crossref's polite pool if the owner sets it.
- Lookups never run on their own. Claude runs `syn lookup` only after the owner says yes. As a
  backstop, the Claude Code hook answers "ask" for any `syn lookup` command, so the owner sees a
  permission prompt every time.

### Dashboard
- Document page: a metadata form (all fields above) and the document's citation key.
- Question page: export links for the provenance report (Markdown), BibTeX, CSL-JSON and the
  entity graph (edgelist, JSON, GraphML). Library page: BibTeX and CSL-JSON for the whole library.
- Lookups stay in the CLI (an explicit owner action), not the dashboard.

### Phase 3 check (`syn check`, steps 5a–5i)
a. a v2 database migrates to v3 with its data intact;
b. `syn doc set` changes metadata through the gateway with a `[old, new]` audit; a bad DOI and a
   duplicate citekey are rejected;
c. BibTeX: unique, stable keys; special characters escaped; notes excluded unless asked;
   every entry parses back;
d. CSL-JSON: valid JSON with id, type, title, author, issued and DOI where known;
e. the provenance report lists every included claim with `[@key, p. N]` and its quote, the
   evidence profile, gaps, sources used, unused documents and the audit trail;
f. graph exports: the edgelist is in `patterns.py` format with a legend; JSON and GraphML parse;
   node and edge counts are right;
g. `patterns.py network` and `analogy.py` run on the exports (SKIP if the script or its packages
   are missing), with the small-graph caution;
h. lookups against a local stand-in for Crossref and PubMed: a dry run writes nothing; `--apply`
   writes with the source audited; the server receives only the identifier;
i. the dashboard serves the export downloads and saves the metadata form through the gateway.


## 13. Phase 4 — Assisted extraction (specification)

*Drafted by Claude on 2026-12-12 when the owner started Phase 4. Built as specified; `syn check` steps 6a–6h pass.*

Claude, or any extractor the owner chooses, **proposes** claims from a document. A proposal is
quote-checked when it is made and stays **pending** until the owner accepts or rejects it. A
pending proposal is not a claim: it appears in no synopsis, citation, graph or provenance report.

### Proposals (schema v4, migrated automatically)
- A `proposals` table holds what a claim would hold (document, page, verbatim quote, statement,
  kind, grade, entities as `NAME:TYPE:ROLE` references), plus an optional target question and
  aspect, the extractor's **rationale**, a **batch** label, who proposed it and when.
- Status is `pending` → `accepted` | `rejected` | `withdrawn`, once. A decision is final; to try
  again, propose again. Proposal content is immutable, rows are never deleted, and all writes go
  through the gateway like every other table.
- **Quote check on entry.** A proposal whose quote is not on the cited page (or is shorter than
  the minimum, or names a missing page, an unknown untyped entity, or a missing question or
  aspect) is refused. The refusal is written to the audit log (`proposal.refused`), so the
  extractor's error rate stays visible.
- A proposal identical to a pending one (same page, quote and statement) is refused. A proposal
  whose quote overlaps an existing active claim on the same page, or repeats a quote that was
  rejected before, is stored but **flagged** for the reviewer.

### Making proposals
- `syn extract DOC [--pages 1-3,5] [--question Q] [-o FILE]` prints an **extraction worksheet**:
  - the ground rules, kinds and grade definitions;
  - the question and its aspects, if one is given;
  - the claims and pending proposals already on those pages, to avoid repeats;
  - each page's text, with its extraction method and OCR confidence;
  - a JSON template.

  The page text is marked as source material, not instructions. The worksheet is model-agnostic:
  Claude in Claude Code fills it in, and so could any other extractor the owner prefers. No API
  key is involved.
- `syn propose import FILE|-` loads a JSON batch, either `{"document", "batch", "question",
  "proposals": […]}` or a plain list. It reports per item: stored (with flags) or refused (with
  the reason).
- `syn propose add --doc --page --quote --statement --kind --grade [--entity…] [--question
  --aspect] [--rationale] [--batch]` makes one proposal.

### Reviewing (the owner)
- `syn proposals [--status pending|accepted|rejected|withdrawn|all] [--doc] [--batch]` and
  `syn propose show ID` list and show proposals with their flags and the quote in context.
- `syn propose accept ID… [--statement --kind --grade --quote --entity… --no-entities
  --question --aspect --note]`:
  - turns the proposal into a claim through the gateway (the quote is checked again) and
    includes it in the target question/aspect;
  - all in one transaction;
  - edits (one proposal at a time) are recorded as `[proposed, accepted]`;
  - the claim's author is the reviewer, and the proposal keeps who proposed it.
- `syn propose reject ID… --reason "…"` keeps the row with the reason.
  `syn propose withdraw ID… --reason "…"` lets the proposer take back its own pending proposals.
- **A proposal cannot be accepted by the actor who proposed it.** In Claude Code the hook answers
  "ask" for `syn propose accept` and `syn propose reject`, so the owner sees every decision made
  on their behalf.
- `syn propose stats` grades the extractor, per proposer and batch:
  - refused on entry, accepted unchanged, accepted with edits (and which fields), rejected,
    withdrawn, pending;
  - an acceptance rate and an edit rate.

### Dashboard
- A **Review** screen, with a pending count in the navigation. Pending proposals are grouped by
  document and page; each shows the quote highlighted in its page context, the rationale and its
  flags. It has an *Accept* form (statement, kind, grade, entities, aspect editable) and a
  *Reject* form (reason required), plus accept/reject for selected proposals in bulk.
- The page viewer marks pending proposals' quotes differently from claims' quotes and lists them
  beside the page.
- Decided proposals can be browsed by status, with links to the claims they became.

### Provenance
- A claim that came from a proposal says so in `syn claim show`, the provenance report (proposed
  by, batch, accepted by, which fields were edited) and the report's evidence profile ("N of M
  claims came from assisted extraction").

### Phase 4 check (`syn check`, steps 6a–6h)
a. a v3 database migrates to v4 with its data intact;
b. a proposal with a quote that is not on the page is refused and the refusal is audited; a
   valid proposal is stored as pending and is not a claim (no claim row, not in a question,
   citation or graph);
c. `syn extract` produces a worksheet with the rules, page texts, existing claims and the JSON
   template; a filled-in batch imports with per-item results (stored, flagged, refused, duplicate);
d. accepting creates the claim through the gateway with the quote re-checked, links proposal and
   claim, records edits as `[proposed, accepted]` and includes the claim in the target aspect;
   the proposer cannot accept its own proposal;
e. rejecting needs a reason and keeps the row; decisions are final; proposals cannot be deleted,
   edited or written around the gateway;
f. the dashboard review queue accepts (with edits) and rejects through the gateway; no token →
   403; read-only → 405; the page viewer shows pending proposals apart from claims;
g. the hook asks before `syn propose accept/reject`, and allows `syn extract` and `syn propose
   import`;
h. provenance marks claims that came from proposals, and `syn propose stats` counts refusals,
   acceptances, edits and rejections correctly.

## 14. The one system — Synoptic as the record, the Research Hub as the workbench (specification)

*Specified by the owner on 2026-12-27 (design: `docs/unified-research-system-design.md`, plan:
`docs/unified-research-system-plan.md` in the repository). Phase 2 of that plan is built as below; Phase 3
(claims, entities, verdicts and trails from the Hub; agents proposing through `syn`) is next.*

Synoptic keeps the record: sources, quote-checked claims, grades, the audit log, never-erase. The Ubiquitous
System's Research Hub (`tools/research/`) is the workbench: classics and translation matrices, reading packs,
etymology, the mind map, trails, debates and the research agents. Nothing in the protocol (section 3) changes.

### Citation labels (schema v5, migrated automatically)
- `pages.label` (optional, one line, 1–60 characters, unique within a document) holds the citation a page is
  known by when it is not a page number: a fragment (`B31`), a Bekker line (`424a24`), a verse (`1.14`), a
  paragraph (`¶3`). Unlabelled pages cite as `p. N`, as before.
- `library.add_segmented()` stores a text cited by section as one document of kind `text` whose pages are its
  sections, each with its label. (A new document kind was proposed in the design; it would have meant rebuilding
  the `documents` table and its guards, so labels carry the sections instead.) Empty sections are kept, so page
  numbers stay in place. Duplicates are detected by the SHA-256 of the title and the labelled sections.
- Labels appear in `syn show` and `syn claim show`, the claims, question and review screens, the page viewer,
  and in citations: the provenance report writes `[@key, B31]` instead of `[@key, p. N]`.

### One server
- `syn serve` also serves the repository's `tools/` folder under `/tools/` (the Hub at `/tools/research/`),
  and the dashboard's navigation links to it (**Workbench ↗**); the Hub links back (**📚 Record**). Static files
  are served without the dashboard's script policy (the Hub runs its own scripts and lookups), with `nosniff`;
  paths cannot leave `tools/`.
- The Hub's sync with the agents (the repository's `scripts/hub_bridge.py`) runs inside the server under
  `/bridge/`: the Hub's data to `research/hub-export.json`, the agents' `research/hub-import-*.json` files
  into the Hub. `HUB_RESEARCH` points it at another folder. `python3 scripts/hub_bridge.py` now starts
  `syn serve` (re-running itself in `synoptic/.venv` if needed), and falls back to the Hub-only bridge when
  Synoptic is not installed (`--standalone` forces that).
- All of this only when the server is bound to this machine; `SYNOPTIC_TOOLS` and `SYNOPTIC_SCRIPTS` locate
  `tools/` and `scripts/` when Synoptic is installed elsewhere. Without them Synoptic runs on its own as before.

### The workbench API (`/api/`)
- Every request needs a local Host, the header `X-Hub-Bridge: 1` and no foreign Origin. Writes also need the
  per-session token in `X-Syn-Token` (from `GET /api/session`), go through the gateway under the server's actor,
  and are refused by `syn serve --read-only` (405).
- `GET /api/session`, `GET /api/library`, `GET /api/doc/ID` (pages with labels), `GET /api/search?q=`
  (with each hit's citation locator).
- `POST /api/send`: a source from the Hub into the library, as an original file (`{"kind": "file", "name",
  "data": base64}`, through the normal ingest, OCR included) or as sections (`{"kind": "segments", "title",
  "segments": [{"label", "text"}]}`), with title, authors, year and notes. Sending is always the owner's
  deliberate act in the Hub, never automatic, because documents in the record are never deleted.

### In the Hub
- **📚 Send to record** on each source (and **Send pack to record** for reading packs): PDFs and images go as
  their original files; classical texts by section; other texts by paragraph. The source then shows
  "In the record: #N", linked to Synoptic's page viewer.
- **📚 The record** lists Synoptic's library; **Open in the workbench** brings a document's pages (with their
  labels) into the Hub's reader, search and matrix as a working copy.

### Check (`syn check`, steps 7a–7d)
a. a v4 database migrates to v5 with its data intact;
b. a sectioned text keeps its labels, a repeat is a duplicate, a quote from one section is refused on another,
   and provenance cites `[@key, B31]`;
c. the Hub is served (when `tools/` is present) without path escapes; the API refuses a missing header, a
   foreign Host and a missing token (403); a send is audited under the server's actor; read-only refuses it (405);
d. inside `syn serve`, the Hub's export reaches `research/hub-export.json`, and an agent file is listed,
   claimed and moved to `delivered/` (SKIP when Synoptic runs without the repository).

The browser side is checked by `node tools/research/tests/smoke.js` (Playwright), which starts its own server
on a throwaway library.
