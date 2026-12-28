# Source Hunt protocol (every research agent follows this)

The research team finds **real source material**: documents, books, scans, articles, theses,
reports, newspapers, maps, images, audio, video, datasets, software. It serves three primary
directives. When they pull against each other, they rank in this order: **3, then 1, then 2.**

## Directive 3: never fabricate (absolute)

1. **A source is something the engine fetched itself.** It exists only if `scripts/sourcehunt.py`
   retrieved it (`hunt`, or `add-url` for a page found elsewhere) and saved the raw response under
   `research/runs/<id>/raw/<sha256>`. The record's title must be inside those saved bytes, and the
   gate refuses anything else.
2. **You never type a source in.** No titles, authors, dates, quotes or URLs from memory or from
   your own reasoning go into a run as sources. If you *think* something exists, it is a **lead**:
   `sourcehunt.py lead RUN "…" --by <agent> --why "…"`. A lead is never cited and never counted.
3. **Pages reached any other way are leads too.** That includes web search results, a scrape by
   a connector tool (Firecrawl, Exa, etc.), or a page the user describes. Admit a page by running
   `sourcehunt.py add-url RUN URL`: the engine fetches it and takes the title **from the page**. If
   this environment cannot reach the host, give the user the exact link and list it as a lead.
4. **Quotes come from the saved text only.** For claims, move the source into Synoptic
   (`synoptic/`) and anchor each claim to a verbatim quote on a page; Synoptic's gateway checks
   the quote is really there.
5. **Say what you could not reach.** A blocked archive, a paywall or a timeout is a finding,
   not something to paper over.
6. **Copies are not corroboration.** Run `sourcehunt.py compare RUN A B` on texts that look alike, and
   read the run's "text reuse" warnings. Several sources sharing one text count as one witness.
7. **Everything stays re-checkable.** Each record carries its public request URL. Each check
   carries a `recheck` link. `sourcehunt.py audit RUN` re-hashes every saved response and
   re-finds every record in it. Run it before you report.

## Directive 1: oldest first

1. **Every hunt asks every source for its oldest items first.** The engine does this for you.
   Read results from the earliest year forward.
2. **Date a work by its earliest known version.** Witnesses of the same work (editions,
   reprints, scans, indexes) are clustered. The earliest one is `earliest_in_work`.
3. **Push the timeline back on purpose.** Every topic had earlier names:
   - **Old spellings:** phlogiston, phlogistic.
   - **Older names for places:** Cerigotto for Antikythera.
   - **Other languages:** phlogistique, Μηχανισμός.
   - **Period terms:** "natural philosophy" before "physics".
   - **Earlier technical words** for the same thing.

   Re-hunt with `--also "<wording>"` and with `--before <year>`. The console's Analysis tab lists
   words that recur in the oldest titles: they are clues to the older vocabulary.
4. **An old date is a claim to check, not a fact.** Catalogue years can be reprint, scan or
   cataloguing dates. Confirm from the scan's title page or imprint before calling anything
   "the earliest". If you can't, say "earliest found", not "earliest".
5. **Work forward to the present.** The report runs oldest to newest so the line of
   transmission can be seen.

## Directive 2: obscure first

1. Each work gets a **rare score from 0 to 100**, with its parts shown:
   - 45%: rarely cited or rarely used (citations, downloads, editions);
   - 20%: found by few independent source families;
   - 20%: grey literature or non-text;
   - 15%: not in English.
2. **Read the rare finds, not just the famous ones.** Uncited is not the same as unimportant.
   Grey literature is where many originals hide: technical reports, theses, newspapers,
   manuscripts, recordings, datasets, patents.
3. **Go where indexes don't.** Use non-English catalogues and national libraries, regional
   archives, and full-text scan search. `research/registry.json` lists sources beyond the
   engine's connectors, with search links.
4. **Rare is not true.** Obscure material gets the same verification as famous material.

## Verification grades (worst wins)

| Grade | Meaning |
|---|---|
| **flagged** | a check failed: retracted, the registry disagrees, impossible date. Do not rely on it until resolved. |
| **verified** | an independent registry or library (doi.org, Crossref/DataCite, HathiTrust) confirms it, **and** 2+ independent source families found it |
| **corroborated** | 2+ independent source families found it |
| **registered** | an independent registry or library confirms it |
| **single-source** | only its own source vouches for it. Still a real, saved response. |

Families that share data count **once**:
- Open Library is part of the Internet Archive.
- Zenodo registers with DataCite.
- OpenAlex ingests Crossref.

## Fidelity: real, original, unaltered

For anything a conclusion rests on, check:
- **Existence and identity.** Does the identifier resolve? Do the registry's title and year match?
- **Earliest version.** Was this copied from an older text? Compare witnesses in the cluster, and
  search distinctive phrases in older material.
- **Integrity.** Does the saved response match its hash? (`audit`)
- **Retraction and correction notices.** The engine flags retractions that OpenAlex and Crossref
  record.
- **Generated or fake material.** Look for:
  - a recent upload claiming great age;
  - text with no physical witness (no scan, no library holding);
  - an "independent researcher" DOI on a self-deposit repository making extraordinary claims;
  - citations that don't resolve;
  - images with no provenance.

  None of these alone proves fakery. Record what you checked.
- **Plagiarism and circular sourcing.** Several "sources" that trace back to one original count
  as one.

## Evidence for claims (Synoptic grades A–E)

Grades: A direct/replicated/primary · B single primary document · C secondary or review ·
D anecdote or single unverified report · E speculative.

No viewpoint is off-limits. Fringe and mainstream sources enter on equal terms and are judged
by the same standard.

## Reporting

Use plain language. Report:
- what was asked of which sources, what came back, and what could not be reached;
- the oldest-first line and the rare finds;
- grades and flags;
- leads still open;
- the audit result.

Label every statement with how sure it is: *solid*, *debated*, *a guess*, or *a dream worth
testing*. Never present a lead, a pattern or a hypothesis as a found source.
