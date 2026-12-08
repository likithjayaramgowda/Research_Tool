# 4. Citation styles are formatted at display time

Date: 2026-11-19
Status: Accepted

## Context
Students must cite in the style their department requires (APA, MLA, Chicago and others), and they
may switch style as they move between assignments. LitLens shows a citation on every answer
sentence and names every paper, so the choice touches almost every screen.

## Decision
Papers are stored as **structured data**: authors (family and given name), year, journal, volume,
issue and page range. Citation text is never stored. A set of pure functions in `lib/citation.ts`
turns that data into text for the chosen style: in-text labels for chips, short names for lists,
and full reference-list entries.

Six styles are supported to start: APA 7, MLA 9, Chicago (author-date), Harvard, IEEE and
Vancouver. They cover three families: author-date, author-page and numbered. The choice lives in a
menu and is remembered in the browser. Answers record which paper and page a sentence cites, never
how to write it, so they re-format the moment the style changes.

## Consequences
- Switching style is instant and consistent everywhere. Adding a style means adding a case to a few
  functions plus tests.
- Correctness depends on the metadata being complete. Metadata will come from the paper itself
  (slice 2.x) and may be incomplete or wrong, so the student should be able to edit it. Not built yet.
- Formatting rules are encoded by hand and tested against known-correct examples, but they cover
  journal articles only (no DOIs, editors, books or 7+ author rules). The UI and docs say to check
  against the style guide.
- Numbered styles need the order papers are first cited in an answer, so that numbering is computed
  per answer.
- In a later slice the style could be saved per account (it is per browser for now).

## Update
See [ADR 0006](0006-citation-styles-in-the-shell.md): references now degrade gracefully when
metadata is missing, and this decision is conditional on what slice 1.2 shows the parser extracts.

## Update, 2026-12-08: arXiv preprints
A paper with an arXiv ID (`papers.arxiv_id`) and no journal is formatted as a preprint in all six
styles, with arXiv in place of the journal and the DOI arXiv assigns
(`https://doi.org/10.48550/arXiv.<id>`, per https://info.arxiv.org/help/doi.html). Nothing about a
journal is then marked missing.

- APA 7 follows the owner's wording and a university guide (guides.lib.monash.edu/apa-7/articles).
- MLA, Chicago, Harvard, IEEE and Vancouver were **not** confirmed against their official guides
  (blocked or behind a login). They follow secondary guides and convention.
- The parser does not read journal names today, so an arXiv paper that was later published is
  also cited as a preprint.
