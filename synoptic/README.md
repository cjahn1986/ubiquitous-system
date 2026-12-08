# Synoptic

A local research platform built on the **Synoptic Research Protocol**: put documents in a
library, extract their text (OCR for scans), and record **claims** anchored to verbatim quotes
on specific pages, linked to **entities**. Everything runs on your machine. No accounts, no API keys.

The design is in [`BRIEF.md`](BRIEF.md). The research ground rules are in [`CLAUDE.md`](CLAUDE.md).
**Status: Phase 2.** Phase 1: library + OCR, claims, entities, `syn` gateway, write hook, dashboard.
Phase 2: questions laid side by side (synopsis grid, agreement matrix, timeline, gap finder) and
writing from the dashboard.

## 1. Install the prerequisites

You need **Python 3.11 or newer** and **Tesseract OCR**.

| OS | Python | Tesseract |
|---|---|---|
| macOS | `brew install python@3.12` | `brew install tesseract` |
| Ubuntu / Debian | `sudo apt install python3 python3-venv` | `sudo apt install tesseract-ocr` |
| Fedora | `sudo dnf install python3` | `sudo dnf install tesseract` |
| Windows | [python.org](https://www.python.org/downloads/) installer (tick "Add to PATH") | [UB-Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki) (default folder is found automatically) |

Check them with `python3 --version` and `tesseract --version`.
For languages other than English, install the language pack (for example `tesseract-ocr-deu`)
and set `SYNOPTIC_OCR_LANG=deu`, or `eng+deu` for both.

## 2. Install Synoptic

From this `synoptic/` folder:

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate          # Windows: .venv\Scripts\activate
```

```bash
pip install -e ".[dev]"
```

```bash
syn init
```

```bash
syn check
```

`syn check` runs the full Phase 1 and Phase 2 checks in a throwaway folder and prints a PASS/FAIL table.
An existing Phase 1 database is upgraded automatically the next time you run any `syn` command.
Your real library lives in `synoptic/data/`. Set `SYNOPTIC_HOME` to keep it somewhere else.

## 3. Use it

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

## 4. The dashboard

```bash
syn serve --open
```

This opens <http://127.0.0.1:8765/>, on your machine only. The screens are:
- **Library**: documents, full-text search, a research-note form, and a page viewer that highlights
  the quotes claims are anchored to. On a page, **select text** to fill the quote of the *Add a claim*
  form; the gateway checks the quote before anything is saved.
- **Claims**: filter by kind, grade, status, document or entity. Contradictions have a red edge.
  Click a claim number to link, include, supersede or retract it.
- **Entities**: each entity with its claims grouped by kind and the entities it appears with; add entities and aliases.
- **Questions**: open a question; its page shows the synopsis grid, the agreement/contradiction
  matrix, the gaps and the timeline, with forms to add aspects, include candidate claims and exclude claims.
- **Audit log**: every write that went through the gateway.

Writes from the dashboard are recorded under your username (or `syn serve --actor NAME`).
Use `syn serve --read-only` for a view with no forms. Stop it with Ctrl+C.

## How the protocol is enforced

| Rule | Enforcement |
|---|---|
| Claims are anchored | the gateway rejects a quote that is not on the cited page |
| All writes go through `syn` | raw SQL writes fail (`no such function: syn_gateway`). The Claude Code hook in `hooks/` also blocks direct database writes |
| Never erase | SQLite triggers refuse every DELETE and any change to a claim's content |
| Everything is logged | an append-only `audit_log`, written in the same transaction as each change |
| Dashboard writes are deliberate | each request must name this machine as its host, and each form carries a per-session token, so other websites cannot write to your library |

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `SYNOPTIC_HOME` | `synoptic/data` | where the database and library files live |
| `SYNOPTIC_ACTOR` | your username | who the audit log records (`--actor` overrides it) |
| `SYNOPTIC_TESSERACT` | found on PATH | full path to the tesseract executable |
| `SYNOPTIC_OCR_LANG` | `eng` | Tesseract language(s) |
