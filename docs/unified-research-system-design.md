# One research system: Synoptic as the record, the Research Hub as the workbench

*Design, 27 Dec 2026. Status: awaiting the owner's approval. Nothing is built until it is approved.*

## Why

The owner researches across disciplines, connecting ancient and modern subjects, to find what lies
*between* them and to close the gaps in what they know or think they know. Two tools grew up to serve
that, on separate branches, and they overlap:

- **Synoptic** (on `main`): the rigorous record. Documents in a library, claims anchored to a verbatim
  quote on a page, graded A–E, never erased, every write audited, Claude only *proposes* claims.
- **Research Hub** (on `research-hub`): the exploring workbench. Classics and translation matrices,
  reading packs, etymology, mind map, trails, debates and verdicts, data timeline, 11 research agents,
  and a bridge to them.

Kept apart, research lives in two places and the Hub's verdicts rest on nothing that has been checked.
Joined, exploration happens in the Hub and evidence lives in Synoptic, with a firm line between the two.

## Goals

1. **One launch, one address.** A single command starts Synoptic's dashboard and the Research Hub
   together, with the agent bridge built in.
2. **Shared sources.** A document or reading pack in the Hub can be sent into Synoptic's library (its
   text then searchable and quotable there), and Synoptic's library can be opened in the Hub's reader
   and translation matrix.
3. **Exploration becomes evidence only through the gateway.** Selecting a passage in the Hub can record a
   quote-checked claim in Synoptic. Agents propose; the owner accepts or rejects.
4. **The map and the record line up.** Hub map nodes match Synoptic entities by name; a node shows the
   Synoptic claims about it; a link can cite the claims behind it.
5. **Verdicts rest on claims.** A debate verdict of *supported* or *plausible* must cite active Synoptic
   claims. A link with no cited claims stays a hypothesis, however confident it sounds.
6. **Trails and questions meet.** A Hub trail can be tied to a Synoptic question; the trail then shows that
   question's synopsis gaps as open threads.
7. **The agents follow the protocol.** They explore with the Hub's tools and write evidence only through
   `syn` (`extract`, `propose`), under their own names.
8. **Everything on `main`**, with both test suites passing.

## Non-goals

- Merging the two data stores into one. Synoptic keeps its SQLite database; the Hub keeps its browser
  storage for the workbench (map, trails, matrix, etymology cache). (Can come later, feature by feature.)
- Rewriting the Hub in Python, or Synoptic's dashboard in JavaScript.
- Changing the Synoptic Research Protocol or any of its nine ground rules.

## Anti-goals (would make this a failure even if it worked)

- Any path by which unchecked text becomes a Synoptic claim, or a proposal is accepted without the owner.
- Weakening the gateway, the audit log, the never-erase triggers or the write hook.
- Sending library content to an outside service without the owner's OK (Synoptic rule 9).
- Losing anything now on `research-hub`, `bridge-with-controls`, `findings/` or the private `research/`.

## Constraints

- Local only: the server listens on 127.0.0.1. No accounts, no API keys, no build step for the Hub.
- Synoptic's web safety stays: local `Host` header on every request, the per-session token on every write.
- Synoptic documents can never be deleted, so nothing is sent to the library automatically.
- Python 3.11+, standard library server, `pypdf`/`pypdfium2`; Tesseract only for OCR.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen by the owner)** | Synoptic is the record, the Hub the workbench, one server, explicit sync points | Two stores remain, each with a clear job; the sync points need careful building and tests |
| B | Rebuild the Hub's features inside Synoptic's dashboard, one database | Single store and full audit trail, but the biggest rewrite and the most risk to working features |
| C | Both on `main` side by side, cross-linked | Quick and safe, but research would still live in two places |

## The design

### 1. One server: `syn serve`

- `syn serve` keeps serving Synoptic's dashboard at its current paths and also serves the repo's
  `tools/` folder under `/tools/`, so the Hub is at `/tools/research/` and the workshop at `/tools/`.
  Synoptic's navigation gains a **Workbench** link; the Hub's header gains a **Record** link.
- The Hub-to-agents bridge (now `scripts/hub_bridge.py`) moves into the same server: the Hub's data is
  written to `research/hub-export.json` as the owner works, and agents' `research/hub-import-*.json`
  files are taken in, exactly as today. `scripts/hub_bridge.py` stays as a thin wrapper that starts
  `syn serve`, so the old command still works.
- A small JSON API under `/api/` lets the Hub reach Synoptic: library list and page text, search,
  claims and entities, record a claim, send a document. Reads need a local `Host` and the header
  `X-Hub-Bridge: 1`; writes also need the per-session token, which the Hub fetches from `/api/session`
  (the custom header makes cross-site pages unable to read it). Every write calls the gateway.
- `--read-only` disables the API's writes as it disables the dashboard's.
- **Port (my call):** Synoptic's default, 8765. The Hub's browser data is tied to the address it was
  opened at (it was `localhost:8000`), so on first use the owner moves it once with
  *Hub & agents → Export* on the old address and *Import* on the new one. `syn serve --port 8000` keeps
  the old address instead, for an owner who prefers that.

### 2. Shared sources (Synoptic schema v5)

- **Page labels.** Synoptic anchors claims to numbered pages; classical texts are cited by section
  (*De anima* 424a24, fragment B31, John 1.14). Schema v5 adds `pages.label` (optional text). Claims,
  the grid, citations (`[@key, B31]` instead of `p. N` when a label exists) and the provenance report
  show the label. Migrates automatically, like v2–v4.
- **Hub → record.** Each Hub source gets **Send to record**: a PDF or image goes as its original file
  through Synoptic's normal ingest (OCR included); a text, web page, note or classical text goes as its
  pages/segments, each segment one page carrying its citation label, as a new document kind `segmented`.
  Duplicates are detected by SHA-256 as today (of the file, or of the canonical segment text). The Hub
  remembers the Synoptic document id and shows "In the record: #N". Reading packs get **Send pack to
  record**. Sending is always a deliberate act, never automatic, because the record never forgets.
- **Record → Hub.** The Hub's archive gains a **Record** filter listing Synoptic's library; opening one
  pulls its pages into the Hub's reader, search and translation matrix (as a linked working copy).

### 3. Claims, entities, verdicts, trails

- **Record a claim from the Hub.** Selecting text in the reader or matrix offers **Record claim** (the
  selection toolbar's new button) when the source is in the record: a form with the quote filled in,
  statement, kind, grade, entities and an optional question/aspect. It calls `gateway.add_claim` as the
  owner, so the quote check, audit and grades all apply; a quote not on the page is refused with the
  gateway's message. *(Not a proposal: a proposal cannot be accepted by its own proposer, and the owner
  is the authority. Agents propose.)*
- **Entities on the map.** A map node is matched to a Synoptic entity by name or alias. Its panel shows
  the entity's active claims (statement, grade, source and label, linked to Synoptic's page viewer) and
  offers **Make entity** when there is none.
- **Links cite claims.** A map link can list Synoptic claim ids as its evidence (picked from the claims
  that mention both entities, or typed). The map draws links with no cited claims as hypotheses.
- **Verdicts.** `hub.py add verdict` and the Hub refuse *supported* or *plausible* without at least one
  cited active claim; *contested* needs claims on both sides or a recorded `contradicts` link;
  *unsupported*, *hypothesis* and *refuted* may stand on reasons alone. The verdict note names the claims.
  (The existing Logos ↔ Information verdict, *unsupported*, stays valid.)
- **Trails ↔ questions.** A trail can be tied to a Synoptic question (or open one from the trail). The
  trail's side panel then lists the question's gaps as open threads, linked to Synoptic's question screen.

### 4. The agents

- Research agents keep `hub.py` for exploring, and use `syn search / show / extract / propose import`
  for evidence, always with `--actor <agent-name>`. Advocate and skeptic propose their evidence with a
  batch label for the debate; the conductor's verdict cites claims only after the owner has accepted
  the proposals. The `permissions.ask` rules and the write hook stay as they are.
- `hub.py whoami` and the conductor's research mode say what is in the record and what is pending review.

### 5. Getting both onto one branch

- New branch `unified` off `main`. `research-hub` is merged in; the five conflicts (`.gitignore`,
  `CLAUDE.md`, `tools/sw.js`, `tools/manifest.webmanifest`, `tools/node-explorer.html`) keep both sides.
  The root `.claude/settings.json` keeps `main`'s hooks and permissions plus the conductor.

## Phases and checks

1. **Merge.** The Hub, its agents, scripts, reading packs and `findings/` on `unified`. Check: Synoptic's
   tests and `syn check` pass; the Hub's browser tests pass (archive, matrix, map, trails, bridge).
2. **One server and shared sources.** `syn serve` with `/tools/`, the bridge and `/api/`; schema v5;
   Send to record; the Record filter in the archive. Check: new Synoptic tests (migration v4→v5 intact;
   labels in citations and provenance; API safety: wrong Host, missing header or token refused;
   read-only refuses writes); browser tests sending a PDF, a note and the reading pack, and opening a
   record document in the matrix.
3. **Claims, entities, verdicts, trails, agents.** Check: a correct quote from the Hub becomes an audited
   claim, a fabricated one is refused and nothing is written; map node ↔ entity; verdict rules enforced
   in `hub.py` and the Hub; trail shows question gaps; agent instructions updated; BRIEF.md section 14
   written and `syn check` steps 7a–7h added and passing.

Each phase ends with both suites green and a commit; no pull request until the owner asks.

## Left to the builder

Exact screen layouts, API field names, the Hub's caching of record documents, test fixtures, and how
the `segmented` kind's canonical text is serialized for hashing.
