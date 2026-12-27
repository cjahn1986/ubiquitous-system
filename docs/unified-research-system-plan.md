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

## Phase 2 — One server and shared sources

1. **Schema v5:** `pages.label` (optional citation label); document kind `segmented`. Migration v4→v5
   keeps data intact; `syn check` step 7a. Labels shown in `syn show`, claims, grid, citations
   (`[@key, B31]` instead of `p. N`) and provenance.
2. **`syn serve` serves `tools/`** under `/tools/` (Hub at `/tools/research/`), with a **Workbench** link in
   Synoptic's navigation and a **Record** link in the Hub's header; same Host check and read-only mode.
3. **Bridge in the server:** move `hub_bridge.py`'s hub ⇄ agents sync into `synoptic/web/` (shared code);
   `scripts/hub_bridge.py` becomes a wrapper that runs `syn serve` (old command still works).
4. **`/api/` for the Hub:** `GET /api/session` (token; local Host + `X-Hub-Bridge: 1`), `GET /api/library`,
   `GET /api/doc/<id>` (pages + labels), `GET /api/search`, `POST /api/send` (a file → `library.ingest`;
   segments → gateway `add_document`, kind `segmented`, SHA-256 of canonical segment text). Writes need the
   token; read-only refuses them.
5. **Hub side:** *Send to record* on each source and *Send pack to record*; "In the record: #N" badge;
   archive **Record** filter listing Synoptic's library; opening one pulls its pages into reader/matrix.
6. **Checks:** Synoptic tests for v5 migration, labels in citations/provenance, `/tools/` serving, API
   safety (foreign Host, missing header, missing token → 403; read-only → 405), send-file/send-segments,
   duplicate detection. Browser: send a PDF, a note and the reading pack; open a record document in the
   matrix. `syn check` steps 7a–7d.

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
7. **Docs:** BRIEF.md section 14; Synoptic and root CLAUDE.md; README.
8. **Checks:** a correct quote from the Hub becomes an audited claim and a fabricated one is refused with
   nothing written; entity matching; verdict rules; trail gaps. `syn check` steps 7e–7h.
