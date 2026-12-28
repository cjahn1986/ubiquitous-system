---
name: source-hunt
description: Find real source material on any topic (books, scans, articles, theses, reports, newspapers, maps, images, audio, video, datasets) across a dozen open archives at once, oldest first and obscure first, with every item backed by a saved API response and re-checkable. Use for any research task that needs sources, the earliest known version of something, rare or rarely cited material, or verification that a source is real.
---

# source-hunt

Engine: `scripts/sourcehunt.py`. It uses the Python standard library only, and all its sources are keyless. **Rules:** `research/PROTOCOL.md` is binding. Never type a source in. Anything not fetched by the engine is a *lead*.

```bash
python3 -I scripts/sourcehunt.py hunt "phlogiston" --also "phlogistique" --also "phlogistic" --before 1900
```
- `--also` adds another wording (old spellings, former names, other languages).
- `--before` and `--after` limit the years.
- `--sources a,b` picks connectors; `--limit N` sets results per source per pass; `--verify N` sets how many works get network checks.

```bash
python3 -I scripts/sourcehunt.py show latest --oldest      # also: --rare  --flagged  --all  --mentions  --json  -n 50
python3 -I scripts/sourcehunt.py audit latest              # re-hash every saved response, re-find every record (run before reporting)
python3 -I scripts/sourcehunt.py add-url latest URL        # admit a page found elsewhere; its title comes from the page
python3 -I scripts/sourcehunt.py lead latest "..." --by NAME --why "..."   # an unverified pointer, never a source
python3 -I scripts/sourcehunt.py chain latest UID_OR_DOI --depth 3 [--forward]   # citation chains, oldest references first
python3 -I scripts/sourcehunt.py compare latest A B        # shared wording: uids, files or URLs
python3 -I scripts/sourcehunt.py watch add NAME "query" --also "..."; python3 -I scripts/sourcehunt.py watch run NAME   # what's new since last time
python3 -I scripts/sourcehunt.py send latest UID... --download   # into Synoptic via `syn add` (needs `syn init` once)
python3 -I scripts/sourcehunt.py sources --check           # which connectors answer from here
python3 -I scripts/sourcehunt.py serve                     # live console at http://127.0.0.1:8777
```

## What a run contains
`research/runs/<id>/` holds:
- `run.json`: records, works, grades, ledger, leads, rejected;
- `events.ndjson`: the live event stream;
- `report.md`: oldest first, rare finds, the verification ledger, and how to re-check;
- `raw/<sha256>`: every response exactly as received.

## Reading results
- **year:** the source's date. The earliest witness of a clustered work is `scores.earliest_in_work`.
- **on_topic:** the topic's words are in the title or summary. Everything else is a full-text mention, which can still be a key source.
- **obscurity (0-100):** shown with its parts.
- **grade:** verified > corroborated > registered > single-source; flagged means a check failed.
- **checks[].recheck:** a public link to repeat each check.

Connectors: openalex, crossref, europepmc, arxiv, datacite, zenodo, doaj, internet_archive, openlibrary, osti, ntrs, europeana, wikisource, commons. More archives with search links are in `research/registry.json`.
