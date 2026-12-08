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

- **Phase 2 — Synopsis:** "questions" that gather claims across sources into a side-by-side
  view: agreement and contradiction matrices, a timeline, a gap finder (what no source covers),
  and writing from the dashboard through the gateway.
- **Phase 3 — Pattern engine bridge:** export the entity–claim graph to the Ubiquitous System
  (`scripts/patterns.py network`, `analogy.py`). Citation/provenance export (BibTeX, CSL-JSON),
  and optional lookups of outside metadata (DOI/OpenAlex/PubMed) with the owner's OK.
- **Phase 4 — Assisted extraction:** Claude proposes claims from a document. Each one is
  quote-checked and stays pending until the owner accepts it.
