# Terrain, Geology & Legal Framework — Reference

## Geology / mineralization quick map
- **Wet Mountains:** Precambrian granite/gneiss core. **Rosita Hills / Silver Cliff** — Tertiary volcanic centers
  (silver, gold, lead, zinc; Bassick breccia pipe). Thorium/rare-earth veins (Wet Mtns thorium district). Some placer gold.
- **Sangre de Cristo:** Uplifted Precambrian blocks + Paleozoic sediments (Sangre de Cristo Formation red beds,
  limestones — *Marble Mtn / Caverna del Oro area hosts carbonate rock & caves*). Districts: Crestone, Blanca, Hayden Creek,
  Grape Creek. Mineral occurrences: gold, copper, lead-silver, tungsten.
- **Spanish Peaks:** Tertiary igneous intrusions with radiating dikes; minor mineralization; coal in the Raton Basin around them.
- **Raton Basin / Trinidad:** coal; Fishers Peak basalt mesa.
- **Arkansas Valley / Plains:** sedimentary — low odds for lode gold; *high* odds for cached/lost coins, trade goods, trail artifacts, flood debris.
- **Placers:** check Arkansas River tributaries draining mineralized ranges; historic placer records in MRDS.
- **Rule of thumb for evaluating "lost mine" stories:** does the geology permit the claimed ore? Gold in unaltered
  limestone or sandstone is a red flag; gold near intrusive contacts, breccias, quartz veins is plausible.

## Remote-sensing & map toolkit
- **USGS 3DEP LiDAR** (1 m DEM where available) via The National Map — reveals old roads, foundations, mine dumps, adits, ditches, enclosures under vegetation. Hillshade from multiple sun angles; slope & local relief models.
- **USGS TopoView** historic quads (1890s+), **GLO plats** (1860s+), **NAIP** and historical aerials (USGS EarthExplorer, 1930s–1950s USDA aerials).
- **Google Earth Pro historical imagery**, Sentinel-2 / Landsat for vegetation anomalies.
- **Colorado mine-hazard / AML inventory** — locate adits/shafts (also a safety list).
- **Land status:** BLM **Colorado surface management** maps, USFS MVUM, **COMaP (Colorado Ownership, Management & Protection)** layer, county assessor GIS parcels.
- **Python stack:** `rasterio`, `geopandas`, `pyproj` (coordinate transforms incl. NAD27↔NAD83/WGS84 — old maps are NAD27!), `pysolar`/`skyfield` (sun angles), `richdem`/`whitebox` (viewsheds, hillshade).

## Legal framework (summary — confirm current text with gov search before any field work)
**Federal land (USFS San Isabel NF / Comanche Nat'l Grassland, BLM):**
- **ARPA** (16 U.S.C. 470aa–mm): artifacts > 100 years old on federal land — excavation/removal without permit is a federal crime.
- **Antiquities Act (1906)**, **NAGPRA** (human remains / cultural items), **NHPA**.
- **36 CFR 261.9** (USFS: prohibits damaging/digging/removing archaeological or historical resources); recreational detecting may be tolerated in some disturbed areas — **ask the district office in writing**. BLM: "casual use" rules; same ARPA constraint.
- **Wilderness areas** (Sangre de Cristo Wilderness, Greenhorn Mountain Wilderness, Spanish Peaks Wilderness): no mechanized equipment; ground disturbance effectively prohibited.
- **National Park Service units** (Great Sand Dunes NP & Preserve, Bent's Old Fort NHS, Sand Creek Massacre NHS): **all detecting & collecting prohibited.**
- **Military** (Piñon Canyon Maneuver Site, Fort Carson): off-limits.
- **Mining claims:** a mineral discovery on federal land is claimable under the 1872 Mining Law — but "treasure" is not a mineral.

**State of Colorado:**
- **C.R.S. 24-80-401 et seq.** — historical, prehistorical & archaeological resources on **state-owned land**: permit from the **State Archaeologist (History Colorado / OAHP)** required; unauthorized excavation is a crime.
- **C.R.S. 24-80-1301 et seq.** — **unmarked human graves**: must stop and report; applies on ALL land incl. private.
- **State Trust Lands (State Land Board)** — generally not open to the public except leased recreation parcels.
- **State parks / wildlife areas** (Lake Pueblo SP, etc.): park-specific rules; some allow detecting by permit on beaches only.
- **Treasure trove / found property:** Colorado has no clear treasure-trove statute; outcome depends on common-law categories (lost, mislaid, abandoned, embedded) and who owns the land. **Always have a written agreement with the landowner** before searching private land, including split of finds.
- **Trespass:** Colorado criminal trespass; posted or not, private land requires permission. Ranches dominate the region.

**Practical:** Research anywhere; *dig* only on private land with written permission, or with the right permit.
