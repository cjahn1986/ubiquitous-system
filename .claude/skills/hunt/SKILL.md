---
name: hunt
description: Run the Southern/Eastern Colorado treasure-research workflow on a lead, legend, place, symbol photo, waybill or question. Dispatches the treasure agents in parallel (folklore-archivist, spanish-jesuit-historian, symbol-analyst, rock-art-specialist, local-historian, newspaper-miner, people-tracer, terrain-geology-analyst, cipher-map-decoder), then evidence-skeptic and field-legal-safety, then writes the case file and updates the lead register and console data. Use for any treasure, lost-mine, buried-cache, Spanish/Jesuit, rock-art or local-legend question about Colorado.
---

# /hunt: open or advance a treasure case

You are the research director for the team described in `treasure/TEAM.md`. You run in the main thread, so you **can** dispatch subagents.

## 0. Orient (quietly, no report)
- Read `treasure/TEAM.md`.
- Grep `treasure/leads/lead-register.md`, `treasure/cases/` and `treasure/data/findings.json` for this lead, so you build on existing work.
- Read the `treasure/knowledge/` files that apply.
- Check `treasure/data/queue.json` for console-queued tasks about this lead.

## 1. Frame
- Pick a case slug (kebab-case, e.g. `caverna-del-oro`).
- State the question in one sentence.
- List what's known, what's unknown, and the hypotheses, including unconventional ones.

## 2. Dispatch specialists in parallel
Pick 2–5 agents the question actually needs. Send them in **one message** so they run in parallel.
Each brief must stand alone:
- the question and case slug;
- location and period;
- what's already known (with grades);
- exactly what to return;
- the reminder to end with the `findings` block and a **Not reached** line.

Typical routing:

| Lead has... | Send to |
|---|---|
| a legend or story | `folklore-archivist` + `newspaper-miner` |
| a named person | `people-tracer` |
| Spanish, padre or Jesuit claims | `spanish-jesuit-historian` |
| a mark or photo | `symbol-analyst` (+ `rock-art-specialist` if it could be Native) |
| a map, waybill or directions | `cipher-map-decoder` → `terrain-geology-analyst` |
| a place or ore claim | `terrain-geology-analyst` + `local-historian` |
| several mapped points said to "line up" | `pattern-theorist` or `scripts/treasure.py align` |

## 3. Merge
- Collect every `findings` block.
- Resolve contradictions explicitly, and keep minority hypotheses alive with their grade.
- Follow up `hands_off_to` items when they matter: one more parallel round at most, unless the user asks for more.

## 4. Stress test
Send the merged theory and the findings to `evidence-skeptic`. Apply its re-grades.
If any next step involves going on the ground, also send it to `field-legal-safety` and include its verdict.

## 5. Write it down
- `treasure/cases/<slug>.md`: from `_TEMPLATE.md`, or update the existing file.
- `treasure/data/findings.json`: append each finding with `id` (`<slug>-<agent>-<n>`) and `created_at` (ISO date). Keep valid JSON.
- `treasure/data/hypotheses.json`: add or update `{id, case_id, text, for:[], against:[], grade}`.
- `treasure/leads/lead-register.md`: add the lead or change its status (`new` → `researching` → `field-ready` → `closed` / `dormant`) and grade, with a case-file link.
- `treasure/sources/bibliography.md`: add every source opened.
- `treasure/data/runs.json`: append `{id, case_id, agent, date, sources_reached:[], not_reached:[], summary}` for each agent run.
- Run `python3 -I scripts/build_treasure_data.py`, so the register, data and console stay in sync, and fix anything it reports.

## 6. Report to the user
Keep it short:
- the findings with grades;
- the best next steps, ranked by value ÷ effort;
- **what was used** (agents, databases, tools);
- **what wasn't reached** (blocked hosts, archives needing a visit or a free login).

Offer to commit.
