# Plan: one research system (Synoptic as the record, Research Hub as the workbench)

Builds `docs/unified-research-system-design.md` (approved 27 Dec 2026) on the `unified` branch.
Each phase ends with both test suites green and a commit. No pull request until the owner asks.

## Phase 1 — Merge the Research Hub in ✅ (27 Dec 2026)

- [x] Branch `unified` off `main`; merge `research-hub` (app, 11 research agents, conductor research
      mode, bridge, `hub.py` / `classics.py` / `etym.py`, reading pack, `findings/`).
- [x] Resolve the five conflicts keeping both sides: `.gitignore` (`.venv/`, private `/research/`,
      bytecode), `tools/sw.js` (caches the Orchestra and the Hub; `ubiq-v8`), `tools/manifest.webmanifest`,
      `tools/node-explorer.html` (main's `?q=` handling), `CLAUDE.md` (both layouts and tool lists).
- [x] Synoptic: `pytest` 250 passed, 8 skipped (Tesseract absent); with Tesseract 5.3.4 and
      numpy/scipy/networkx installed, `syn check` passes all 36 steps (including 5g, the bridge to `scripts/`).
- [x] Synoptic's write hook allows `hub.py` / `classics.py` commands and blocks direct database writes.
- [x] Browser: workshop home links the Orchestra and the Hub; the Hub opens with the bridge; starter set
      and reading pack load; the matrix aligns *De anima* by citation; Greek search is accent-insensitive;
      the `findings/` verdict lands on the existing link; an agent file arrives through the bridge; map,
      trail (with 🎓) and etymology pages open; no page errors.

## Phase 2 — One server and shared sources ✅ (28 Dec 2026)

- [x] **Schema v5:** `pages.label` (citation label, one line, unique per document); migration v4→v5 keeps data.
      *Change from the design:* no new document kind. `documents.kind` is fixed by a table constraint, and
      rebuilding that guarded table was not worth the risk, so sectioned texts are kind `text` and their labels
      carry the sections (`library.add_segmented`). Labels show in `syn show`, `syn claim show`, the claims,
      question and review screens, the page viewer, and provenance citations (`[@key, B31]`).
- [x] **`syn serve` serves `tools/`** under `/tools/` (Hub at `/tools/research/`, no dashboard CSP, no path escapes),
      **Workbench ↗** in Synoptic's navigation, **📚 Record** in the Hub's header.
- [x] **Bridge in the server:** `scripts/hub_bridge.py`'s sync loaded by `synoptic/web/hub.py`; the old command
      now starts `syn serve` (re-running in `synoptic/.venv` if needed) and falls back to the Hub-only bridge
      when Synoptic is absent.
- [x] **`/api/`:** session, library, doc, search, send (file or sections); header + Host + Origin checks;
      writes need the token, go through the gateway, are audited under the server's actor; read-only → 405.
- [x] **Hub:** 📚 Send to record, Send pack to record, "In the record: #N", the 📚 Record view, open a record
      document in the workbench (`syn-<id>`, pages with labels).
- [x] **Checks:** Synoptic `pytest` 270 passed (12 new in `tests/test_hub.py`); `syn check` 40/40 (7a–7d new);
      `node tools/research/tests/smoke.js` 16/16 (committed: the Hub's first repeatable test).

### Gaps noticed (27 Dec) and where they went
- Old command without Synoptic → falls back to the Hub-only bridge. *Done in Phase 2.*
- No repeatable browser test → `tools/research/tests/smoke.js`. *Done in Phase 2.*
- Tesseract is not installed in cloud sessions, so `syn check` fails its OCR steps there; the session-start hook
  installs Python packages only. *Setup step: `apt-get install -y tesseract-ocr` (or add it to the cloud
  environment's setup script).*
- Research now lives in two private places (Synoptic's `synoptic/data/`, the Hub's browser storage).
  *Phase 3: one "back up everything" step.*
- Merging `unified` into `main` waits for the owner; `bridge-with-controls` stays separate.

## Phase 3 — Claims, entities, verdicts, trails, agents

1. **Record claim** from a Hub selection (reader and matrix) when the source is in the record:
   `POST /api/claim` → `gateway.add_claim` as the owner; refusal message shown, nothing written.
2. **Entities:** map node ↔ entity by name/alias; node panel lists the entity's active claims (linked to
   Synoptic's page viewer); *Make entity*. `GET /api/entity?name=`, `POST /api/entity`.
3. **Links cite claims:** a link holds `claims: [ids]`; the map draws uncited links as hypotheses.
4. **Verdict rules** in `hub.py add verdict` (new `--claims`) and in the Hub: *supported*/*plausible* need
   ≥1 active cited claim; *contested* needs claims on both sides or a `contradicts` link.
5. **Trails ↔ questions:** tie a trail to a Synoptic question (or open one); its gaps become open threads.
6. **Agents:** research agents and the conductor use `syn search/show/extract/propose import --actor <agent>`
   for evidence; advocate/skeptic propose with a debate batch label; `hub.py whoami` reports the record.
7. **Backup:** one step that saves both stores (Synoptic's database and library files; the Hub's export).
8. **Docs:** extend BRIEF.md section 14; Synoptic and root CLAUDE.md; README.
9. **Checks:** a correct quote from the Hub becomes an audited claim and a fabricated one is refused with
   nothing written; entity matching; verdict rules; trail gaps. `syn check` steps 7e–7h.
