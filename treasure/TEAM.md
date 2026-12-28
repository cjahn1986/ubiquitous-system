# Treasure research team: Southern & Eastern Colorado

A research workspace for lost mines, buried caches, Spanish and Jesuit legends, outlaw loot and trail-era
artifacts across **Southern, Eastern and Southeastern Colorado**:

- **Pueblo County** and the City of Pueblo (the Arkansas–Fountain confluence)
- **The Wet Mountains**: Greenhorn Mountain, Hardscrabble, Rosita/Silver Cliff/Querida, San Isabel NF
- **The Sangre de Cristo Range**: the Wet Mountain Valley side, the San Luis Valley side, the Spanish Peaks, the Raton Basin
- **The Arkansas Valley & SE plains**: Bent's Fort, the Purgatoire (Picketwire), Comanche National Grassland, and Baca, Las Animas, Otero, Bent, Prowers, Kiowa and Crowley counties
- Adjacent: Fremont, Custer, Huerfano, Costilla, Alamosa, Saguache, Conejos and El Paso counties

## Philosophy
- **Open inquiry, no gatekeeping.** Fringe, folk, oral-tradition and alternative interpretations (pre-Columbian
  contact claims, undocumented Jesuit mining, coded treasure signs) are investigated seriously. Mainstream
  scholarship is one input, not a veto.
- **Grade evidence; don't censor it.** Every claim gets a grade, so we always know what is documented, what is
  plausible and what is pure legend. Legends are data: they often keep a real place, person or event in distorted form.
- **Source chains matter.** Track who first told a story, when, and where it was printed.
- **Test patterns against a null.** "These five marks line up" means nothing until random marks are shown not to
  line up as well (`scripts/treasure.py align`, or ask the `pattern-theorist`). This is the repo's core discipline.
- **Field work stays legal and safe.** Research is unrestricted; digging is not. `field-legal-safety` reviews any
  plan that goes on the ground.

## Evidence grades
| Grade | Meaning |
|---|---|
| **A** Documented | Primary source: archive document, contemporary newspaper, GLO plat, court record, dated artifact |
| **B** Corroborated | Two or more independent secondary sources, or one strong secondary plus physical evidence |
| **C** Single-source | One published account, unverified |
| **D** Folklore/oral | Legend, family story, campfire tale; no traceable original |
| **E** Speculative | A researcher's hypothesis or pattern inference (ours or others') |
| **X** Contradicted | Evidence actively conflicts with the claim (keep it on file and say why) |

## The team (`.claude/agents/`)
| Agent | Use it for |
|---|---|
| `conductor` | The repo's main agent. Routes treasure questions through the `/hunt` workflow below |
| `folklore-archivist` | Every version of a legend, its source chain, core vs. accretions, motifs |
| `spanish-jesuit-historian` | Entradas, Franciscans vs. Jesuits, 1767, colonial mining, coins, armor, land grants, colonial archives |
| `symbol-analyst` | Marks and signs, always with a differential (survey mark, herder, devotional, rock art...) |
| `rock-art-specialist` | Petroglyphs, pictographs, archaeoastronomy, epigraphy claims |
| `local-historian` | Forts, trails, camps, deeds, patents, claims, floods, robberies |
| `newspaper-miner` | Systematic newspaper searches with spelling/OCR variants; earliest printing of a legend |
| `people-tracer` | Did a named person exist? Census, burials, patents, registers, prison and military records |
| `terrain-geology-analyst` | Coordinates, maps, LiDAR, geology fit, waybill geometry, land status |
| `cipher-map-decoder` | Waybills, maps, ciphers, old units, authenticity |
| `evidence-skeptic` | Stress test before any conclusion or field trip (read-only) |
| `field-legal-safety` | Law, permits, landowners, safety; GO / CONDITIONS / NO-GO |
| `pattern-theorist` | (science team) Is a spatial or numeric pattern real or a fooling one? |

## The `/hunt` workflow
`/hunt <question or lead>` (skill in `.claude/skills/hunt/`) runs in the main thread, so it can dispatch agents in parallel:
brief the specialists → merge → `evidence-skeptic` → `field-legal-safety` (if field work) → write the case → update the
register and data → report what was used and what wasn't reached.

## Findings: the machine-readable output every agent ends with
````
```findings
[{"case_id":"caverna-del-oro","agent":"folklore-archivist",
  "claim":"The 1869 'rediscovery' by Elisha P. Horn first appears in ...",
  "grade":"C","evidence":"One secondary account; original printing not found",
  "sources":[{"title":"...","url":"https://...","type":"secondary","date":"2024-11-28"}],
  "hands_off_to":["newspaper-miner"]}]
```
````
`/hunt` adds `id` and `created_at` and appends each finding to `treasure/data/findings.json`. The console reads that file.
`type` is one of `primary`, `secondary`, `oral`, `web`, `data`.

## Files
| Path | What |
|---|---|
| `treasure/knowledge/01–06` | Regional reference library: legends, colonial/Jesuit, symbols, rock art, timeline, terrain/legal |
| `treasure/knowledge/07-database-registry.md` | Generated from `data/databases.json`: ~80 free sources by subfield, with reachability |
| `treasure/data/*.json` | Structured data: leads, findings, hypotheses, sites, timeline, symbols, databases, runs, geo |
| `treasure/cases/` | One file per lead (`_TEMPLATE.md`) |
| `treasure/leads/lead-register.md` | Human-readable register (source for `leads.json`) |
| `treasure/sources/bibliography.md` | Every source consulted, with reliability notes |
| `treasure/evals/` | Known-answer benchmarks and rubric for checking the agents |
| `tools/treasure-console.html` | The interactive Research Console (offline in a browser; AI and live search when hosted on claude.ai) |
| `scripts/treasure.py` | Units, waybill walking, sun azimuths, alignment-vs-null test |
| `scripts/build_treasure_data.py` | Rebuilds `data/*.json`, the registry page, and the console's embedded data |
| `scripts/fetch_treasure_geo.py` | Refreshes counties, rivers and place coordinates from open sources |

After editing knowledge, leads or agents, run `python3 -I scripts/build_treasure_data.py` to refresh the console.
