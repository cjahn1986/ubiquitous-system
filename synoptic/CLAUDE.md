# Synoptic — project memory

A local research platform built on the **Synoptic Research Protocol** (see `BRIEF.md`).
Documents go into a library; claims are anchored to verbatim quotes on specific pages;
entities link the claims. Everything stays on this machine.

## Research ground rules
*(from BRIEF.md section 3 — follow these in every research session)*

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

### Evidence grades
A direct/replicated/primary measurement · B single direct study or primary document/eyewitness ·
C secondary report, review or credible expert opinion · D anecdote, tradition, single unverified
report · E speculative, untested, or source of unknown reliability.

## Working with the gateway (for Claude)
- Find text first: `syn search "words"`, then `syn show DOC --page N` to copy the exact quote.
- Add claims with `--actor claude` so the audit log shows who wrote what:
  `syn claim add --doc D --page P --quote "…" --statement "…" --kind assertion --grade C --entity "Name:type:role" --actor claude`
- Hypotheses from conversation: first `syn note "…" --title "…" --actor claude`, then anchor to that note.
- Use `--json` on any read command for structured output. Read-only `sqlite3 data/synoptic.db "SELECT …"` is allowed.
- The quote check normalizes case, whitespace, curly quotes, dashes, ligatures and line-break
  hyphenation — nothing else. OCR errors in the page text must be quoted as they appear.

## Working with questions (Phase 2)
- Open one per research question: `syn question add "…" --aspect "…" --terms "fts query" --actor claude`.
  Aspects are the facets the answer needs; search terms let the gap finder spot unused sources.
- Gather: `syn question include Q CLAIM… --aspect "…"`; move a claim by including it again with a
  new aspect; `syn question exclude Q CLAIM --reason "…"` (never erased; re-include to undo).
- Read the synopsis with `syn question show Q` and act on `syn question gaps Q`: link claims from
  different sources (`syn claim link A B --stance …`) so the matrix and the "not yet compared"
  gap stay honest; read the unused sources it lists before concluding anything.
- When reporting on a question, follow rule 8: say which sources the synopsis rests on, which
  gaps remain open and which library documents were not used.

## Dev notes
- Package `synoptic/` (db, gateway, library, ocr, queries, synopsis, cli, check, fixtures,
  web/{render,screens,questions,server}). Only `gateway.py` writes. `queries.py` and `synopsis.py`
  are read-only and shared by the CLI and dashboard.
- Schema v2 (Phase 2) adds questions, question_aspects, question_claims; `db.ensure_schema()`
  migrates older databases on the next `syn` command.
- Dashboard writes are POSTs routed in `web/server.py` to gateway calls; every request needs a
  local Host header and every POST the per-session token. `syn serve --read-only` disables writes.
- Database protections: every INSERT/UPDATE calls `syn_gateway()`, a SQL function only
  `db.connect()` registers; DELETE is refused on all tables; claim content is immutable;
  `audit_log` is append-only.
- Hook: `hooks/guard_db_write.py` (PreToolUse), registered in `.claude/settings.json` here and
  in the repo root's `.claude/settings.json`.
- Tests: `python -m pytest`. Full acceptance: `syn check` (BRIEF.md sections 9 and 11).
- Phases 1 and 2 are complete; **do not start Phase 3 until the owner says so.**
