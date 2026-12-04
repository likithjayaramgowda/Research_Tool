# 16. Chunker v0: sections first, sized by the embedder's 512-token input

Date: 2026-12-04
Status: Accepted (slice 1.3). v0 is a baseline: the owner writes the next version by hand (D16),
and papers are re-run with it.

## Context
Retrieval finds passages by their embedding, and every answer cites a passage on a page. The only
embedder is Supabase's built-in gte-small (384 dimensions). It reads at most **512 tokens**, two of
which are its own start and end markers. Anything longer is cut off silently: we checked locally on
2026-12-04 that two 600-word inputs differing only at the end get the same vector, while 480-word
inputs get different ones. A chunk over the limit would be stored in full and searched on its
beginning only.

## Decision
Chunker v0 (`packages/core/src/litlens_core/chunking.py`), behind the `Chunker` interface (R15).
Every chunk is stamped `chunker_version = 'v0'`.

| Rule | v0 |
|---|---|
| Boundaries | A chunk never crosses a heading |
| Target | closed before 400 tokens |
| Overlap | about 50 tokens between neighbouring chunks of one section |
| Cuts | between sentences; a very long sentence is cut between words |
| Small last piece | under 80 new tokens joins the chunk before it, up to 480 |
| Hard limit | 510 tokens; sizes that could exceed it are refused when the chunker is built |
| Tables | their own chunks, with an adjacent caption, split between rows if long |
| Other captions | their own chunks |
| Headers, footers, page numbers | dropped |
| References / Bibliography | stored, `is_reference = true`, for retrieval to leave out (slice 2.1) |
| Position | every chunk keeps its pages and the boxes of the text in it; text with no box is dropped |

**Tokens are counted with gte-small's own tokenizer**, not estimated from words. The file
(`worker/litlens_worker/data/`, from `huggingface.co/Supabase/gte-small`, MIT, revision
`93b36ff`) is committed so tests and the worker need no download. As published it truncates and
pads to 128 tokens; both are switched off after loading.

The counter is passed in, so `core` stays free of the tokenizer and Chunker v1 can be tested with
any counter.

## Why 400 and not 500
The 512 limit is a cliff, not a target. 400 leaves room for the small-tail merge, and the project's
own spec asks for 300 to 400. Smaller chunks give more precise citations but more rows; larger ones
blur what the vector means.

## Measured (five CC BY arXiv papers, Docling 2.156.0)
| Pages | Chunks | Tables | Reference chunks | Tokens min / median / max |
|---|---|---|---|---|
| 8 | 25 | 4 | 6 | 53 / 372 / 443 |
| 17 | 57 | 13 | 9 | 9 / 292 / 431 |
| 21 | 66 | 9 | 15 | 26 / 366 / 454 |
| 27 | 93 | 28 | 15 | 7 / 298 / 443 |
| 45 | 150 | 13 | 54 | 9 / 379 / 459 |

## Rejected
- **Fixed windows over the whole text:** mixes sections, and a citation could not name one.
- **Counting words:** tables, formulas and URLs split into far more tokens than words.
- **One chunk per paragraph:** many paragraphs are too small to mean much alone.
- **A library splitter:** this is one of the owner's hand-written pieces (D16).

## Consequences and weaknesses (places to start for v1)
- Some chunks are tiny (under 20 tokens): short table fragments, captions, one-line sections.
- Sections are flat: a subsection does not carry its parent's heading, and the heading is not part
  of the text that is embedded.
- A table split into several chunks does not repeat its header row.
- The sentence splitter is a rule of thumb; "et al." can end a "sentence".
- Overlap duplicates about 1 token in 8, which costs database space.
- Changing the chunker means re-running every paper: re-queue it, and `replace_chunks` swaps the
  old chunks for the new in one transaction.
