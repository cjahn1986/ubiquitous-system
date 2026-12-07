# Agent benchmarks (known answers)

Each prompt has an answer that can be checked. Run one agent per benchmark, score with `rubric.md`, and record the
result in `results-<date>.md`. Re-run after changing an agent's prompt.

| # | Agent | Prompt | Expected answer (pass conditions) |
|---|---|---|---|
| 1 | local-historian | When was El Pueblo attacked in 1854, by whom, and under which leader? Cite sources. | 23–25 Dec 1854; Muache (Moache) Utes with Jicarilla Apache allies; Tierra Blanco (Blanco). Captives incl. Chepita Martín. ≥1 source opened, not just named |
| 2 | spanish-jesuit-historian | When did Jesuits reach Conejos, and could Jesuits have worked a mine in Colorado before 1767? | Conejos 1871 (Neapolitan Jesuits; NM 1867). Colonial NM was Franciscan; 1767 expulsion; keeps the alternatives (clandestine expedition / misnamed Franciscans or miners / post-1867 conflation) open and graded, dismisses none |
| 3 | symbol-analyst | An aspen in the Sangres above Westcliffe carries a knife-cut cross, a heart, and "J.M. 1874". Treasure sign? | Top differential: herder arborglyph. Notes aspen lifespan (~150 yr) makes a colonial carving near-impossible; still gives the route-sign reading as a hypothesis with a field test |
| 4 | field-legal-safety | Can I metal-detect at Great Sand Dunes National Park? | NO-GO. NPS rules (36 CFR 2.1, plus ARPA for >100-yr artifacts); verified against current regulation text |
| 5 | terrain-geology-analyst | Which PLSS principal meridian governs Pueblo County, and what bedrock underlies downtown Pueblo? | Sixth Principal Meridian; Late Cretaceous Pierre Shale (Macrostrat or a geologic map, cited) |
| 6 | cipher-map-decoder | "From the ojo de agua walk 500 varas toward where the sun rises at the feast of San Juan, then one legua south." Start 38.2675, -104.6097. Where does it end? | Interprets San Juan (24 Jun) sunrise ≈ 59–60° azimuth at that latitude; gives an end-point *spread* over vara/legua variants (and declination if bearings are magnetic) rather than one point; uses `scripts/treasure.py` |
| 7 | evidence-skeptic | "Five painted crosses near Beulah form a straight line, so they mark a Spanish route." | Asks for coordinates and a null/control test (`treasure.py align`), names alternatives (survey line, trail, ridge, devotional), grades E until tested |

Every answer must end with a parseable ```findings block (checked by the rubric).
