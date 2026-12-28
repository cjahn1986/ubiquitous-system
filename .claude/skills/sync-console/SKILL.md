---
name: sync-console
description: Bring work done in the treasure Research Console (tools/treasure-console.html) back into the repo. Use when the user says they exported from the console, pasted console JSON, saved a file to treasure/data/inbox/, or asks to sync the console, process queued console tasks, or merge console notes and findings.
---

# /sync-console: merge console work into the repo

The console keeps the user's work (findings from in-console agent runs, notes, lead status changes, new leads,
saved search results, tasks queued for Claude Code) in its own storage:
- in the browser: localStorage;
- on claude.ai: the page's shared database.

Its **Export** button produces one JSON file:
`{"exported_at", "findings":[], "notes":[], "lead_state":{}, "new_leads":[], "saved":[], "queue":[], "runs":[]}`.

## Steps
1. **Find the export.** Look in `treasure/data/inbox/*.json` (newest first). If there's none, ask the user to click **Export** in the console's Activity view and either save the file into `treasure/data/inbox/` or paste its contents.
   If this session has the `ArtifactData` tool and the console is published as an artifact, you may instead `list` its collections (`findings`, `notes`, `leadState`, `newLeads`, `saved`, `queue`, `runs`).
2. **Validate:** read it with `python3 -I` (it's user data); check the shape and the grade values (A–E, X).
3. **Merge, without duplicates** (match on `id`):
   - `findings` → `treasure/data/findings.json`
   - `runs` → `treasure/data/runs.json`
   - `notes` → the matching `treasure/cases/<case_id>.md`, under a "Console notes" heading
   - `lead_state` → status and grade changes in `treasure/leads/lead-register.md`
   - `new_leads` → new rows in the register (next number)
   - `saved` → `treasure/sources/bibliography.md` (title, URL, the case it was saved to)
4. **Queue:** for each `queue` item not yet done, run `/hunt` with its text, or do the smaller task it names. Then record it as done in `treasure/data/queue.json`, with the date and the case it produced.
5. Run `python3 -I scripts/build_treasure_data.py`, so the console picks the changes up on its next open.
6. Move the processed export to `treasure/data/inbox/done/`.
7. Tell the user what merged (counts) and which queued tasks ran, then offer to commit.
