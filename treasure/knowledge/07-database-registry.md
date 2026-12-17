# Database registry: free online sources by subfield

> Generated from `treasure/data/databases.json` by `scripts/build_treasure_data.py` (2026-12-17). Edit the JSON, not this page.
> Free resources only. Each entry records how it was checked and whether agents can reach it **from the cloud environment**:

> - **reachable**: Agents can fetch it from this cloud environment
> - **challenge**: Site answers with a bot-check page; may need a browser
> - **blocked**: Refused by this environment's network rules; works in your browser, via the Firecrawl connector, or once allow-listed
> - **ratelimited**: Reachable but throttled
> - **browser-only**: Human use only (CAPTCHA or owner forbids automated access)

## Folklore & oral history (19)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [Cobos Collection of Southwestern Folklore (Colorado College digitalCC)](https://digitalcc.coloradocollege.edu/collection/Cobos%20Collection) `cobos` | Rubén Cobos's ~950 field recordings and interviews: corridos, inditas, cuentos, games and songs of Hispano New Mexico and southern Colorado. Search Spanish terms too: tesoro, mina, entierro, luces, llorona, bruja. | challenge | `https://digitalcc.coloradocollege.edu/search?ln=en&c=Cobos+Collection&p={q}` |
| [CWA Pioneer Interviews 1933–34 (History Colorado)](https://www.historycolorado.org/civil-works-administration-research-projects) `cwa-pioneer` | Civil Works Administration interviews with pioneers, arranged by county; PDF scans online. Prime source for 1850s–1880s recollections in Pueblo, Huerfano, Las Animas, Costilla and Conejos counties. | challenge | — |
| [Juan B. Rael Collection / Hispano Music and Culture of the Northern Rio Grande (Library of Congress)](https://www.loc.gov/collections/hispano-music-and-culture-from-the-northern-rio-grande/) `rael` | 1940 recordings of alabados, folk dramas, wedding songs and dance tunes made in Alamosa, Manassa and Antonito, CO and northern NM; public domain. www.loc.gov is blocked in this cloud environment; the finding aid host (findingaids.loc.gov) is reachable. | blocked | `https://findingaids.loc.gov/repositories/3/resources/183` |
| [American Folklife Center collections (Library of Congress)](https://www.loc.gov/research-centers/american-folklife-center/) `loc-afc` | National folklore archive: field recordings, manuscripts, WPA folklore. | blocked | — |
| [American Life Histories: Federal Writers' Project 1936–40 (Library of Congress)](https://www.loc.gov/collections/federal-writers-project/) `wpa-life` | WPA life-history interviews, including Colorado informants. | blocked | `https://www.loc.gov/collections/federal-writers-project/?q={q}` |
| [Thompson Motif-Index of Folk-Literature (Wikisource, vol. 1)](https://en.wikisource.org/wiki/Motif-Index_of_Folk-Literature/Volume_1) `motif-index` | Stith Thompson's motif catalogue (N500–N599 treasure motifs live in vol. 5; only vol. 1 is transcribed here). For vol. 5 search archive.org for FF Communications 106–109, 116–117. | reachable | — |
| [Internet Archive](https://archive.org) `archive-org` | Scanned books and serials: county histories, New Mexico Historical Review, USGS bulletins, treasure magazines, brand books. Full-text index (fts backend) returns snippets even for lending-only books: Eberhart 1961/69/73, Bancroft, Probert 1977, Thomas's Forgotten Frontiers (1932). Phrase-search one phrase at a time (boolean AND is ignored); OCR is noisy. Metadata API: advancedsearch.php. | reachable | `https://archive.org/services/search/beta/page_production/?service_backend=fts&user_query=%22{q}%22&hits_per_page=50` |
| [HathiTrust full-text search](https://babel.hathitrust.org/cgi/ls) `hathitrust` | Full-text search across ~18M volumes; public-domain (pre-1930) volumes readable in full. | blocked | `https://babel.hathitrust.org/cgi/ls?q1={q};anyall1=phrase;lmt=ft` |
| [Google Books API](https://www.googleapis.com/books/v1/volumes) `google-books` | Snippet search inside books; finds which book first printed a legend detail. Unauthenticated quota is small; space requests out. | ratelimited | `https://www.googleapis.com/books/v1/volumes?q={q}` |
| [Digital Public Library of America](https://dp.la) `dpla` | Aggregates US library/museum digital items, incl. Mountain West and Colorado contributors. The DPLA API needs a free key; use the web search. | challenge | `https://dp.la/search?q={q}` |
| [Mountain West Digital Library](https://mwdl.org/) `mwdl` | Regional aggregator (UT, NV, ID, MT and partners). | reachable | — |
| [Colorado Encyclopedia](https://coloradoencyclopedia.org/) `co-encyclopedia` | Peer-reviewed short articles on Colorado history and people, with bibliographies. | challenge | `https://coloradoencyclopedia.org/search/node?keys={q}` |
| [New Mexico Digital Collections (UNM)](https://nmdigital.unm.edu/) `nm-digital` | Digitized photographs, manuscripts and maps from UNM libraries. | reachable | `https://nmdigital.unm.edu/digital/search/searchterm/{q}` |
| [OpenAlex](https://openalex.org) `openalex` | 250M+ scholarly works with abstracts; full-text search. Without a key, requests share a small free daily budget per IP; a free key raises it. | reachable | `https://api.openalex.org/works?search={q}&per-page=25&select=id,title,publication_year,doi` |
| [BASE: Bielefeld Academic Search Engine](https://www.base-search.net/) `base` | Repository aggregator incl. theses and grey literature. | reachable | `https://www.base-search.net/Search/Results?lookfor={q}` |
| [Colorado Historic Newspapers Collection](https://www.coloradohistoricnewspapers.org/) `chnc` | Full-text Colorado papers 1859–present, filterable by county, city and title. Regional titles include The Colorado Chieftain / Colorado Daily Chieftain (Pueblo), Pueblo Courier, Silver Cliff Rustler, Rosita Index, Sierra Journal (Rosita), Wet Mountain Tribune, Walsenburg World, Huerfano County News, Las Animas Leader, Bent County Democrat, Trinidad Enterprise, El Moro Monitor, Crestone Miner, Saguache Chronicle, El Demócrata del Condado de Costilla. | blocked | `https://www.coloradohistoricnewspapers.org/?a=q&txq={q}` |
| [History Colorado collection search (Hart Research Library)](https://www.historycolorado.org/search-the-collection) `hc-collections` | Catalogue of books, manuscripts, maps, newspapers, photographs. | challenge | — |
| [Center of Southwest Studies, Fort Lewis College](https://swcenter.fortlewis.edu/collections/our-collections) `swcenter` | Finding aids and the Marmot digital archive (photos, documents, oral histories). | reachable | — |
| [Open Library catalogue (Internet Archive)](https://openlibrary.org/) `openlibrary` | Book editions, publishers, dates and borrowable scans; settles publication dates. | reachable | `https://openlibrary.org/search?q={q}` |

## Spanish colonial & Jesuit (20)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [Internet Archive](https://archive.org) `archive-org` | Scanned books and serials: county histories, New Mexico Historical Review, USGS bulletins, treasure magazines, brand books. Full-text index (fts backend) returns snippets even for lending-only books: Eberhart 1961/69/73, Bancroft, Probert 1977, Thomas's Forgotten Frontiers (1932). Phrase-search one phrase at a time (boolean AND is ignored); OCR is noisy. Metadata API: advancedsearch.php. | reachable | `https://archive.org/services/search/beta/page_production/?service_backend=fts&user_query=%22{q}%22&hits_per_page=50` |
| [HathiTrust full-text search](https://babel.hathitrust.org/cgi/ls) `hathitrust` | Full-text search across ~18M volumes; public-domain (pre-1930) volumes readable in full. | blocked | `https://babel.hathitrust.org/cgi/ls?q1={q};anyall1=phrase;lmt=ft` |
| [Google Books API](https://www.googleapis.com/books/v1/volumes) `google-books` | Snippet search inside books; finds which book first printed a legend detail. Unauthenticated quota is small; space requests out. | ratelimited | `https://www.googleapis.com/books/v1/volumes?q={q}` |
| [Colorado Encyclopedia](https://coloradoencyclopedia.org/) `co-encyclopedia` | Peer-reviewed short articles on Colorado history and people, with bibliographies. | challenge | `https://coloradoencyclopedia.org/search/node?keys={q}` |
| [Documentary Relations of the Southwest (Arizona State Museum)](https://statemuseum.arizona.edu/research/office-ethnohistorical-research) `drsw` | Master index of 17,000+ document clusters (~500,000 pages) of Spanish colonial records, 16th century to 1821. The old drsw.arizona.edu host no longer resolves. | reachable | `https://uamr.lib.arizona.edu/item/79579` |
| [PARES: Portal de Archivos Españoles (incl. Archivo General de Indias)](https://pares.mcu.es/ParesBusquedas20/catalogo/search) `pares` | Catalogue and digitized images of Spanish state archives: AGI Seville (Guadalajara, México audiencias), Simancas. Use in a normal browser. Search 'Nuevo México', 'Cuartelejo', 'Anza', 'minas'. | blocked | — |
| [New Mexico Archives Online (formerly RMOA)](https://nmarchives.unm.edu/) `nm-archives-online` | Finding aids for NM repositories: Spanish Archives of New Mexico (NMSRCA), UNM Center for Southwest Research, NM Highlands, etc.. | reachable | `https://rmoa.unm.edu/results.php?query={q}` |
| [New Mexico Digital Collections (UNM)](https://nmdigital.unm.edu/) `nm-digital` | Digitized photographs, manuscripts and maps from UNM libraries. | reachable | `https://nmdigital.unm.edu/digital/search/searchterm/{q}` |
| [Online Archive of California (incl. Bancroft Library finding aids)](https://oac.cdlib.org/) `oac` | Finding aids; Bancroft holds Mexican/New Mexican documents and Bolton papers. | challenge | `https://oac.cdlib.org/search?query={q}` |
| [Biblioteca Digital Hispánica (Biblioteca Nacional de España)](https://bdh.bne.es/) `bdh` | Digitized Spanish manuscripts, maps and printed books. | blocked | — |
| [Jesuit Online Bibliography (Boston College)](https://jesuitonlinebibliography.bc.edu/) `jesuit-bibliography` | Bibliography of Jesuit history scholarship. | reachable | — |
| [Jesuit Archives & Research Center (St. Louis)](https://jesuitarchives.org/online-resources/) `jarc` | Central US Jesuit archives incl. New Mexico–Colorado Mission records; PDF finding guides. Site says digital collections are migrating; some may be unavailable. | reachable | — |
| [FamilySearch Catalog](https://www.familysearch.org/search/catalog) `familysearch-catalog` | Microfilmed sacramental registers (Archdiocese of Santa Fe, Conejos, Trinidad parishes), county deeds and probate. | reachable, free-login | — |
| [Numista coin catalogue](https://en.numista.com/) `numista` | Coin types with mint marks and dates: reales, escudos, Mexican republic coinage, trade tokens. | blocked | `https://en.numista.com/catalogue/index.php?r={q}` |
| [OpenAlex](https://openalex.org) `openalex` | 250M+ scholarly works with abstracts; full-text search. Without a key, requests share a small free daily budget per IP; a free key raises it. | reachable | `https://api.openalex.org/works?search={q}&per-page=25&select=id,title,publication_year,doi` |
| [CORE open-access research](https://core.ac.uk/) `core` | Open-access full texts (theses, journal articles). | reachable | `https://core.ac.uk/search?q={q}` |
| [BASE: Bielefeld Academic Search Engine](https://www.base-search.net/) `base` | Repository aggregator incl. theses and grey literature. | reachable | `https://www.base-search.net/Search/Results?lookfor={q}` |
| [Center of Southwest Studies, Fort Lewis College](https://swcenter.fortlewis.edu/collections/our-collections) `swcenter` | Finding aids and the Marmot digital archive (photos, documents, oral histories). | reachable | — |
| [RAE Nuevo Tesoro Lexicográfico (incl. Diccionario de Autoridades, 1726–39)](https://ntlle.rae.es/) `ntlle` | Historical Spanish dictionaries for colonial vocabulary in derroteros. | blocked | — |
| [Open Library catalogue (Internet Archive)](https://openlibrary.org/) `openlibrary` | Book editions, publishers, dates and borrowable scans; settles publication dates. | reachable | `https://openlibrary.org/search?q={q}` |

## Symbols & survey marks (5)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [HathiTrust full-text search](https://babel.hathitrust.org/cgi/ls) `hathitrust` | Full-text search across ~18M volumes; public-domain (pre-1930) volumes readable in full. | blocked | `https://babel.hathitrust.org/cgi/ls?q1={q};anyall1=phrase;lmt=ft` |
| [Numista coin catalogue](https://en.numista.com/) `numista` | Coin types with mint marks and dates: reales, escudos, Mexican republic coinage, trade tokens. | blocked | `https://en.numista.com/catalogue/index.php?r={q}` |
| [BLM General Land Office Records](https://glorecords.blm.gov/) `glo` | Land patents, survey plats and surveyors' field notes (bearing trees, corners, 'old Spanish' features), 1788 to present. Search runs in a JavaScript app; agents give the user the township/range/section to look up. | reachable | — |
| [NGS survey-mark datasheets & Data Explorer API (NOAA)](https://geodesy.noaa.gov/web_services/data-explorer.shtml) `ngs` | Benchmarks and triangulation stations with descriptions, by PID or location. | reachable | — |
| [NOAA magnetic field calculators (historical declination)](https://www.ngdc.noaa.gov/geomag/calculators/magcalc.shtml) `noaa-declination` | Magnetic declination for a place and year, including historical years. The JSON API needs a free key; the web form does not. Old bearings in waybills and GLO notes are magnetic of their year. | reachable | — |

## Rock art, archaeology & astronomy (10)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [tDAR: the Digital Archaeological Record](https://core.tdar.org/) `tdar` | Archaeological reports and data, incl. Comanche Grassland and Piñon Canyon surveys. | blocked | `https://core.tdar.org/search/results?query={q}` |
| [Colorado Archaeological Society (Southwestern Lore)](https://www.coloradoarchaeology.org/) `cas` | State society; journal Southwestern Lore; chapter contacts. | reachable | — |
| [American Rock Art Research Association](https://www.arara.org/) `arara` | Rock-art research, ethics, recording standards. | reachable | — |
| [Paleoindian Database of the Americas](https://pidba.utk.edu/) `pidba` | Paleoindian point locations and site data. | reachable | — |
| [OpenAlex](https://openalex.org) `openalex` | 250M+ scholarly works with abstracts; full-text search. Without a key, requests share a small free daily budget per IP; a free key raises it. | reachable | `https://api.openalex.org/works?search={q}&per-page=25&select=id,title,publication_year,doi` |
| [CORE open-access research](https://core.ac.uk/) `core` | Open-access full texts (theses, journal articles). | reachable | `https://core.ac.uk/search?q={q}` |
| [BASE: Bielefeld Academic Search Engine](https://www.base-search.net/) `base` | Repository aggregator incl. theses and grey literature. | reachable | `https://www.base-search.net/Search/Results?lookfor={q}` |
| [NOAA Solar Calculator](https://gml.noaa.gov/grad/solcalc/) `noaa-solcalc` | Sunrise/sunset azimuths for any place and date. scripts/treasure.py sun does the same offline. | reachable | — |
| [Stellarium Web](https://stellarium-web.org/) `stellarium-web` | Sky simulation for any date and place. | reachable | — |
| [Pike & San Isabel NF, Cimarron & Comanche National Grasslands](https://www.fs.usda.gov/psicc) `usfs-psicc` | District offices, closures, heritage sites (Picketwire, Vogel Canyon, Picture Canyon). | reachable | — |

## Local history (26)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [CWA Pioneer Interviews 1933–34 (History Colorado)](https://www.historycolorado.org/civil-works-administration-research-projects) `cwa-pioneer` | Civil Works Administration interviews with pioneers, arranged by county; PDF scans online. Prime source for 1850s–1880s recollections in Pueblo, Huerfano, Las Animas, Costilla and Conejos counties. | challenge | — |
| [Internet Archive](https://archive.org) `archive-org` | Scanned books and serials: county histories, New Mexico Historical Review, USGS bulletins, treasure magazines, brand books. Full-text index (fts backend) returns snippets even for lending-only books: Eberhart 1961/69/73, Bancroft, Probert 1977, Thomas's Forgotten Frontiers (1932). Phrase-search one phrase at a time (boolean AND is ignored); OCR is noisy. Metadata API: advancedsearch.php. | reachable | `https://archive.org/services/search/beta/page_production/?service_backend=fts&user_query=%22{q}%22&hits_per_page=50` |
| [HathiTrust full-text search](https://babel.hathitrust.org/cgi/ls) `hathitrust` | Full-text search across ~18M volumes; public-domain (pre-1930) volumes readable in full. | blocked | `https://babel.hathitrust.org/cgi/ls?q1={q};anyall1=phrase;lmt=ft` |
| [Google Books API](https://www.googleapis.com/books/v1/volumes) `google-books` | Snippet search inside books; finds which book first printed a legend detail. Unauthenticated quota is small; space requests out. | ratelimited | `https://www.googleapis.com/books/v1/volumes?q={q}` |
| [Digital Public Library of America](https://dp.la) `dpla` | Aggregates US library/museum digital items, incl. Mountain West and Colorado contributors. The DPLA API needs a free key; use the web search. | challenge | `https://dp.la/search?q={q}` |
| [Mountain West Digital Library](https://mwdl.org/) `mwdl` | Regional aggregator (UT, NV, ID, MT and partners). | reachable | — |
| [Colorado Encyclopedia](https://coloradoencyclopedia.org/) `co-encyclopedia` | Peer-reviewed short articles on Colorado history and people, with bibliographies. | challenge | `https://coloradoencyclopedia.org/search/node?keys={q}` |
| [CoGenWeb (Colorado GenWeb county pages)](https://cogenweb.org/) `cogenweb` | Volunteer transcriptions: county histories, cemetery lists, parish histories (e.g. '100 Years in Colorado's Oldest Parish', Conejos). | reachable | — |
| [New Mexico Archives Online (formerly RMOA)](https://nmarchives.unm.edu/) `nm-archives-online` | Finding aids for NM repositories: Spanish Archives of New Mexico (NMSRCA), UNM Center for Southwest Research, NM Highlands, etc.. | reachable | `https://rmoa.unm.edu/results.php?query={q}` |
| [New Mexico Digital Collections (UNM)](https://nmdigital.unm.edu/) `nm-digital` | Digitized photographs, manuscripts and maps from UNM libraries. | reachable | `https://nmdigital.unm.edu/digital/search/searchterm/{q}` |
| [FamilySearch Catalog](https://www.familysearch.org/search/catalog) `familysearch-catalog` | Microfilmed sacramental registers (Archdiocese of Santa Fe, Conejos, Trinidad parishes), county deeds and probate. | reachable, free-login | — |
| [BLM General Land Office Records](https://glorecords.blm.gov/) `glo` | Land patents, survey plats and surveyors' field notes (bearing trees, corners, 'old Spanish' features), 1788 to present. Search runs in a JavaScript app; agents give the user the township/range/section to look up. | reachable | — |
| [Colorado Historic Newspapers Collection](https://www.coloradohistoricnewspapers.org/) `chnc` | Full-text Colorado papers 1859–present, filterable by county, city and title. Regional titles include The Colorado Chieftain / Colorado Daily Chieftain (Pueblo), Pueblo Courier, Silver Cliff Rustler, Rosita Index, Sierra Journal (Rosita), Wet Mountain Tribune, Walsenburg World, Huerfano County News, Las Animas Leader, Bent County Democrat, Trinidad Enterprise, El Moro Monitor, Crestone Miner, Saguache Chronicle, El Demócrata del Condado de Costilla. | blocked | `https://www.coloradohistoricnewspapers.org/?a=q&txq={q}` |
| [Chronicling America (Library of Congress)](https://www.loc.gov/collections/chronicling-america/) `chronam` | Digitized US newspapers to 1963; moved onto loc.gov in Aug 2025 (old links redirect). | blocked | `https://www.loc.gov/collections/chronicling-america/?q={q}` |
| [Pueblo City-County Library Digital Collections](https://cdm16620.contentdm.oclc.org/) `pccld-digital` | Pueblo and southern Colorado photographs, documents and local-history collections. | blocked | `https://cdm16620.contentdm.oclc.org/digital/search/searchterm/{q}` |
| [Pueblo City-County Library ArchivesSpace](https://archives.pueblolibrary.org/) `pccld-archives` | Finding aids for Special Collections (Robert Hoag Rawlings Public Library). | challenge | `https://archives.pueblolibrary.org/search?q[]={q}` |
| [Denver Public Library Digital Collections (Western History)](https://digital.denverlibrary.org/) `dpl-digital` | 1.1M+ items: photographs, maps, broadsides, Western History Subject Index cards. | reachable | — |
| [History Colorado collection search (Hart Research Library)](https://www.historycolorado.org/search-the-collection) `hc-collections` | Catalogue of books, manuscripts, maps, newspapers, photographs. | challenge | — |
| [Colorado State Archives search](https://archives.colorado.gov/archives-search) `co-state-archives` | Indexes to state records: prison, court, land, military; copies by request (fees). | blocked | — |
| [Center of Southwest Studies, Fort Lewis College](https://swcenter.fortlewis.edu/collections/our-collections) `swcenter` | Finding aids and the Marmot digital archive (photos, documents, oral histories). | reachable | — |
| [National Archives Catalog](https://catalog.archives.gov/) `nara` | Federal records: Army posts (Fort Reynolds, Fort Lyon, Fort Garland), Indian Affairs, Land Office, pension files. The v2 API asks for a free key; the web search does not. | reachable | `https://catalog.archives.gov/search?q={q}` |
| [Sanborn fire insurance maps (Library of Congress)](https://www.loc.gov/collections/sanborn-maps/) `sanborn` | Building-level town maps: Pueblo, Trinidad, Cañon City, Silver Cliff, Walsenburg, La Junta. | blocked | `https://www.loc.gov/collections/sanborn-maps/?q={q}` |
| [Wikidata SPARQL](https://query.wikidata.org/) `wikidata` | Structured facts and coordinates for places and people. | reachable | `https://query.wikidata.org/sparql?format=json&query={q}` |
| [Wikipedia API](https://en.wikipedia.org/w/api.php) `wikipedia` | Articles and coordinates. Rate-limits bursts hard: send a User-Agent, one request every few seconds. | reachable | `https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json` |
| [USGS GNIS Domestic Names](https://edits.nationalmap.gov/apps/gaz-domestic/public/search/names) `gnis` | Official place names incl. historical/variant names. | reachable | — |
| [Open Library catalogue (Internet Archive)](https://openlibrary.org/) `openlibrary` | Book editions, publishers, dates and borrowable scans; settles publication dates. | reachable | `https://openlibrary.org/search?q={q}` |

## Newspapers (3)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [Colorado Historic Newspapers Collection](https://www.coloradohistoricnewspapers.org/) `chnc` | Full-text Colorado papers 1859–present, filterable by county, city and title. Regional titles include The Colorado Chieftain / Colorado Daily Chieftain (Pueblo), Pueblo Courier, Silver Cliff Rustler, Rosita Index, Sierra Journal (Rosita), Wet Mountain Tribune, Walsenburg World, Huerfano County News, Las Animas Leader, Bent County Democrat, Trinidad Enterprise, El Moro Monitor, Crestone Miner, Saguache Chronicle, El Demócrata del Condado de Costilla. | blocked | `https://www.coloradohistoricnewspapers.org/?a=q&txq={q}` |
| [Chronicling America (Library of Congress)](https://www.loc.gov/collections/chronicling-america/) `chronam` | Digitized US newspapers to 1963; moved onto loc.gov in Aug 2025 (old links redirect). | blocked | `https://www.loc.gov/collections/chronicling-america/?q={q}` |
| [Pueblo City-County Library Digital Collections](https://cdm16620.contentdm.oclc.org/) `pccld-digital` | Pueblo and southern Colorado photographs, documents and local-history collections. | blocked | `https://cdm16620.contentdm.oclc.org/digital/search/searchterm/{q}` |

## People & genealogy (19)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [CWA Pioneer Interviews 1933–34 (History Colorado)](https://www.historycolorado.org/civil-works-administration-research-projects) `cwa-pioneer` | Civil Works Administration interviews with pioneers, arranged by county; PDF scans online. Prime source for 1850s–1880s recollections in Pueblo, Huerfano, Las Animas, Costilla and Conejos counties. | challenge | — |
| [American Life Histories: Federal Writers' Project 1936–40 (Library of Congress)](https://www.loc.gov/collections/federal-writers-project/) `wpa-life` | WPA life-history interviews, including Colorado informants. | blocked | `https://www.loc.gov/collections/federal-writers-project/?q={q}` |
| [Digital Public Library of America](https://dp.la) `dpla` | Aggregates US library/museum digital items, incl. Mountain West and Colorado contributors. The DPLA API needs a free key; use the web search. | challenge | `https://dp.la/search?q={q}` |
| [CoGenWeb (Colorado GenWeb county pages)](https://cogenweb.org/) `cogenweb` | Volunteer transcriptions: county histories, cemetery lists, parish histories (e.g. '100 Years in Colorado's Oldest Parish', Conejos). | reachable | — |
| [Jesuit Archives & Research Center (St. Louis)](https://jesuitarchives.org/online-resources/) `jarc` | Central US Jesuit archives incl. New Mexico–Colorado Mission records; PDF finding guides. Site says digital collections are migrating; some may be unavailable. | reachable | — |
| [FamilySearch Catalog](https://www.familysearch.org/search/catalog) `familysearch-catalog` | Microfilmed sacramental registers (Archdiocese of Santa Fe, Conejos, Trinidad parishes), county deeds and probate. | reachable, free-login | — |
| [BLM General Land Office Records](https://glorecords.blm.gov/) `glo` | Land patents, survey plats and surveyors' field notes (bearing trees, corners, 'old Spanish' features), 1788 to present. Search runs in a JavaScript app; agents give the user the township/range/section to look up. | reachable | — |
| [Colorado Historic Newspapers Collection](https://www.coloradohistoricnewspapers.org/) `chnc` | Full-text Colorado papers 1859–present, filterable by county, city and title. Regional titles include The Colorado Chieftain / Colorado Daily Chieftain (Pueblo), Pueblo Courier, Silver Cliff Rustler, Rosita Index, Sierra Journal (Rosita), Wet Mountain Tribune, Walsenburg World, Huerfano County News, Las Animas Leader, Bent County Democrat, Trinidad Enterprise, El Moro Monitor, Crestone Miner, Saguache Chronicle, El Demócrata del Condado de Costilla. | blocked | `https://www.coloradohistoricnewspapers.org/?a=q&txq={q}` |
| [Chronicling America (Library of Congress)](https://www.loc.gov/collections/chronicling-america/) `chronam` | Digitized US newspapers to 1963; moved onto loc.gov in Aug 2025 (old links redirect). | blocked | `https://www.loc.gov/collections/chronicling-america/?q={q}` |
| [Pueblo City-County Library Digital Collections](https://cdm16620.contentdm.oclc.org/) `pccld-digital` | Pueblo and southern Colorado photographs, documents and local-history collections. | blocked | `https://cdm16620.contentdm.oclc.org/digital/search/searchterm/{q}` |
| [Pueblo City-County Library ArchivesSpace](https://archives.pueblolibrary.org/) `pccld-archives` | Finding aids for Special Collections (Robert Hoag Rawlings Public Library). | challenge | `https://archives.pueblolibrary.org/search?q[]={q}` |
| [Denver Public Library Digital Collections (Western History)](https://digital.denverlibrary.org/) `dpl-digital` | 1.1M+ items: photographs, maps, broadsides, Western History Subject Index cards. | reachable | — |
| [History Colorado collection search (Hart Research Library)](https://www.historycolorado.org/search-the-collection) `hc-collections` | Catalogue of books, manuscripts, maps, newspapers, photographs. | challenge | — |
| [Colorado State Archives search](https://archives.colorado.gov/archives-search) `co-state-archives` | Indexes to state records: prison, court, land, military; copies by request (fees). | blocked | — |
| [National Archives Catalog](https://catalog.archives.gov/) `nara` | Federal records: Army posts (Fort Reynolds, Fort Lyon, Fort Garland), Indian Affairs, Land Office, pension files. The v2 API asks for a free key; the web search does not. | reachable | `https://catalog.archives.gov/search?q={q}` |
| [Find a Grave](https://www.findagrave.com/) `findagrave` | Burials, often with photos and obituaries. | blocked | `https://www.findagrave.com/memorial/search?lastname={q}&location=Colorado` |
| [Wikidata SPARQL](https://query.wikidata.org/) `wikidata` | Structured facts and coordinates for places and people. | reachable | `https://query.wikidata.org/sparql?format=json&query={q}` |
| [Wikipedia API](https://en.wikipedia.org/w/api.php) `wikipedia` | Articles and coordinates. Rate-limits bursts hard: send a User-Agent, one request every few seconds. | reachable | `https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json` |
| [BLM Mineral & Land Records System (MLRS)](https://mlrs.blm.gov/) `mlrs` | Mining claims (active and closed), land cases. | reachable | — |

## Terrain, geology & land status (27)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [BLM General Land Office Records](https://glorecords.blm.gov/) `glo` | Land patents, survey plats and surveyors' field notes (bearing trees, corners, 'old Spanish' features), 1788 to present. Search runs in a JavaScript app; agents give the user the township/range/section to look up. | reachable | — |
| [NGS survey-mark datasheets & Data Explorer API (NOAA)](https://geodesy.noaa.gov/web_services/data-explorer.shtml) `ngs` | Benchmarks and triangulation stations with descriptions, by PID or location. | reachable | — |
| [NOAA magnetic field calculators (historical declination)](https://www.ngdc.noaa.gov/geomag/calculators/magcalc.shtml) `noaa-declination` | Magnetic declination for a place and year, including historical years. The JSON API needs a free key; the web form does not. Old bearings in waybills and GLO notes are magnetic of their year. | reachable | — |
| [OpenAlex](https://openalex.org) `openalex` | 250M+ scholarly works with abstracts; full-text search. Without a key, requests share a small free daily budget per IP; a free key raises it. | reachable | `https://api.openalex.org/works?search={q}&per-page=25&select=id,title,publication_year,doi` |
| [CORE open-access research](https://core.ac.uk/) `core` | Open-access full texts (theses, journal articles). | reachable | `https://core.ac.uk/search?q={q}` |
| [Wikidata SPARQL](https://query.wikidata.org/) `wikidata` | Structured facts and coordinates for places and people. | reachable | `https://query.wikidata.org/sparql?format=json&query={q}` |
| [Wikipedia API](https://en.wikipedia.org/w/api.php) `wikipedia` | Articles and coordinates. Rate-limits bursts hard: send a User-Agent, one request every few seconds. | reachable | `https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json` |
| [USGS The National Map Access API (3DEP LiDAR/DEM, NHD, imagery)](https://tnmaccess.nationalmap.gov/api/v1/products) `tnm-access` | Download links for 1 m LiDAR DEMs and other national datasets by bounding box. | reachable | `https://tnmaccess.nationalmap.gov/api/v1/products?datasets=Digital%20Elevation%20Model%20(DEM)%201%20meter&bbox={bbox}` |
| [USGS topoView (historic topographic maps)](https://ngmdb.usgs.gov/topoview/) `topoview` | Every USGS topo since the 1880s, as GeoTIFF/KMZ. | reachable | — |
| [USGS EarthExplorer (historical aerials, Landsat)](https://earthexplorer.usgs.gov/) `earthexplorer` | 1930s–1990s aerial photography and satellite scenes. | reachable, free-login | — |
| [USGS Mineral Resources Data System (MRDS)](https://mrdata.usgs.gov/mrds/) `mrds` | Mines and prospects with commodity, geology and references. USGS stopped systematic updates in 2011; still the best free mine/prospect list. | reachable | — |
| [USGS NGMDB MapView (geologic maps)](https://ngmdb.usgs.gov/mapview/) `ngmdb-mapview` | Published geologic maps at every scale. | reachable | — |
| [Macrostrat geologic units API](https://macrostrat.org/) `macrostrat` | Bedrock units at a point, with age and lithology (CC-BY 4.0). | reachable | `https://macrostrat.org/api/v2/geologic_units/map?lat={lat}&lng={lon}` |
| [Colorado Geological Survey](https://coloradogeologicalsurvey.org/) `cgs` | Mineral districts, geologic hazards, publications. | reachable | — |
| [OpenTopography](https://opentopography.org/) `opentopography` | LiDAR point clouds and DEMs; API with free key. | reachable, free-login | — |
| [USGS GNIS Domestic Names](https://edits.nationalmap.gov/apps/gaz-domestic/public/search/names) `gnis` | Official place names incl. historical/variant names. | reachable | — |
| [PAD-US protected areas (USGS)](https://www.usgs.gov/programs/gap-analysis-project/science/pad-us-data-overview) `padus` | Who manages each parcel of public/protected land. | reachable | — |
| [COMaP: Colorado Ownership, Management & Protection](https://comap.cnhp.colostate.edu/) `comap` | 28,000+ protected-land polygons from 300+ sources: federal, state, easements. | reachable | — |
| [BLM Mineral & Land Records System (MLRS)](https://mlrs.blm.gov/) `mlrs` | Mining claims (active and closed), land cases. | reachable | — |
| [NRCS Soil Data Access](https://sdmdataaccess.nrcs.usda.gov/) `soil-data` | Soil surveys: depth, texture (dig conditions). | reachable | — |
| [National Weather Service API](https://api.weather.gov/) `weather-gov` | Point forecasts and alerts for field days. | reachable | `https://api.weather.gov/points/{lat},{lon}` |
| [US Census TIGERweb](https://tigerweb.geo.census.gov/) `tigerweb` | County and other boundaries (used for the console map). | reachable | — |
| [USGS National Hydrography Dataset services](https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer) `nhd` | Rivers and streams (used for the console map). | reachable | — |
| [Earth Search STAC (Sentinel-2/Landsat on AWS)](https://earth-search.aws.element84.com/v1) `earth-search` | Free satellite scenes for vegetation and disturbance anomalies. | reachable | — |
| [Colorado Parks & Wildlife](https://cpw.state.co.us/) `cpw` | State park and wildlife-area rules, hunting seasons. | reachable | — |
| [Pike & San Isabel NF, Cimarron & Comanche National Grasslands](https://www.fs.usda.gov/psicc) `usfs-psicc` | District offices, closures, heritage sites (Picketwire, Vogel Canyon, Picture Canyon). | reachable | — |
| [BLM Royal Gorge Field Office](https://www.blm.gov/office/royal-gorge-field-office) `blm-rgfo` | BLM land in the Arkansas Valley and southeast Colorado. | reachable | — |

## Maps, documents & ciphers (15)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [Internet Archive](https://archive.org) `archive-org` | Scanned books and serials: county histories, New Mexico Historical Review, USGS bulletins, treasure magazines, brand books. Full-text index (fts backend) returns snippets even for lending-only books: Eberhart 1961/69/73, Bancroft, Probert 1977, Thomas's Forgotten Frontiers (1932). Phrase-search one phrase at a time (boolean AND is ignored); OCR is noisy. Metadata API: advancedsearch.php. | reachable | `https://archive.org/services/search/beta/page_production/?service_backend=fts&user_query=%22{q}%22&hits_per_page=50` |
| [Biblioteca Digital Hispánica (Biblioteca Nacional de España)](https://bdh.bne.es/) `bdh` | Digitized Spanish manuscripts, maps and printed books. | blocked | — |
| [NOAA magnetic field calculators (historical declination)](https://www.ngdc.noaa.gov/geomag/calculators/magcalc.shtml) `noaa-declination` | Magnetic declination for a place and year, including historical years. The JSON API needs a free key; the web form does not. Old bearings in waybills and GLO notes are magnetic of their year. | reachable | — |
| [NOAA Solar Calculator](https://gml.noaa.gov/grad/solcalc/) `noaa-solcalc` | Sunrise/sunset azimuths for any place and date. scripts/treasure.py sun does the same offline. | reachable | — |
| [Denver Public Library Digital Collections (Western History)](https://digital.denverlibrary.org/) `dpl-digital` | 1.1M+ items: photographs, maps, broadsides, Western History Subject Index cards. | reachable | — |
| [Sanborn fire insurance maps (Library of Congress)](https://www.loc.gov/collections/sanborn-maps/) `sanborn` | Building-level town maps: Pueblo, Trinidad, Cañon City, Silver Cliff, Walsenburg, La Junta. | blocked | `https://www.loc.gov/collections/sanborn-maps/?q={q}` |
| [USGS topoView (historic topographic maps)](https://ngmdb.usgs.gov/topoview/) `topoview` | Every USGS topo since the 1880s, as GeoTIFF/KMZ. | reachable | — |
| [US Census TIGERweb](https://tigerweb.geo.census.gov/) `tigerweb` | County and other boundaries (used for the console map). | reachable | — |
| [USGS National Hydrography Dataset services](https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer) `nhd` | Rivers and streams (used for the console map). | reachable | — |
| [David Rumsey Map Collection](https://www.davidrumsey.com/) `david-rumsey` | Georeferenced historical maps. Human use only. | browser-only | — |
| [Old Maps Online](https://www.oldmapsonline.org/) `oldmapsonline` | Map-search gateway across libraries. The owner forbids automated and AI access: agents must not fetch it. Fine for you to use in a browser. | browser-only | — |
| [Library of Congress maps](https://www.loc.gov/maps/) `loc-maps` | Railroad, military, land-grant and county maps. | blocked | `https://www.loc.gov/maps/?q={q}` |
| [Allmaps (IIIF map georeferencing)](https://allmaps.org/) `allmaps` | Georeference any IIIF map image in the browser. | reachable | — |
| [RAE Nuevo Tesoro Lexicográfico (incl. Diccionario de Autoridades, 1726–39)](https://ntlle.rae.es/) `ntlle` | Historical Spanish dictionaries for colonial vocabulary in derroteros. | blocked | — |
| [dCode cipher tools](https://www.dcode.fr/en) `dcode` | Cipher identifiers and solvers. | reachable | — |

## Law & permits (13)

| Source | What's in it | Reach | Search / API |
|---|---|---|---|
| [Colorado State Archives search](https://archives.colorado.gov/archives-search) `co-state-archives` | Indexes to state records: prison, court, land, military; copies by request (fees). | blocked | — |
| [National Archives Catalog](https://catalog.archives.gov/) `nara` | Federal records: Army posts (Fort Reynolds, Fort Lyon, Fort Garland), Indian Affairs, Land Office, pension files. The v2 API asks for a free key; the web search does not. | reachable | `https://catalog.archives.gov/search?q={q}` |
| [PAD-US protected areas (USGS)](https://www.usgs.gov/programs/gap-analysis-project/science/pad-us-data-overview) `padus` | Who manages each parcel of public/protected land. | reachable | — |
| [COMaP: Colorado Ownership, Management & Protection](https://comap.cnhp.colostate.edu/) `comap` | 28,000+ protected-land polygons from 300+ sources: federal, state, easements. | reachable | — |
| [BLM Mineral & Land Records System (MLRS)](https://mlrs.blm.gov/) `mlrs` | Mining claims (active and closed), land cases. | reachable | — |
| [National Weather Service API](https://api.weather.gov/) `weather-gov` | Point forecasts and alerts for field days. | reachable | `https://api.weather.gov/points/{lat},{lon}` |
| [eCFR (Code of Federal Regulations)](https://www.ecfr.gov/) `ecfr` | 36 CFR 261 (Forest Service prohibitions), 43 CFR 8365 (BLM), 36 CFR 2.1 (NPS). | reachable | `https://www.ecfr.gov/api/versioner/v1/full/{date}/title-36.xml?part=261` |
| [GovInfo (U.S. Code, ARPA 16 U.S.C. 470aa–mm)](https://www.govinfo.gov/) `govinfo` | Statutes and official publications. | reachable | — |
| [Colorado Revised Statutes (Colorado General Assembly)](https://leg.colorado.gov/colorado-revised-statutes) `crs` | C.R.S. 24-80 (archaeology, unmarked graves), trespass. | reachable | — |
| [Colorado Parks & Wildlife](https://cpw.state.co.us/) `cpw` | State park and wildlife-area rules, hunting seasons. | reachable | — |
| [Pike & San Isabel NF, Cimarron & Comanche National Grasslands](https://www.fs.usda.gov/psicc) `usfs-psicc` | District offices, closures, heritage sites (Picketwire, Vogel Canyon, Picture Canyon). | reachable | — |
| [BLM Royal Gorge Field Office](https://www.blm.gov/office/royal-gorge-field-office) `blm-rgfo` | BLM land in the Arkansas Valley and southeast Colorado. | reachable | — |
| [Great Sand Dunes National Park & Preserve](https://www.nps.gov/grsa/index.htm) `nps-grsa` | NPS rules (no collecting or detecting). | reachable | — |

