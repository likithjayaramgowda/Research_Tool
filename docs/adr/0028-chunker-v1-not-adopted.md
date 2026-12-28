# 28. Chunker v1 is not adopted; v0 stays

Date: 2026-12-28. Status: accepted (owner's decision, D42). Evidence: [evals/results/README.md](../../evals/results/README.md).

## Context

Chunker v1 (the owner's design, D16) kept v0's passage sizes and changed two things: it flagged end
matter (acknowledgements, funding, data availability and the like) as left out of search, and it gave
each passage a header, "paper title — section", searched by keyword at a low weight and added, shortened,
to the text that is embedded. The hope was fewer places lost to passages that cannot answer a question,
and that a passage which never names its paper could be found by a question that does.

## What was measured

Local, search only, no language model: the 10 RAG demo papers' 664 passages with their ids,
today's any-word search, top 10, 24 gold passages in each half of the golden set. The choice was made
on the tuning half by a rule written first (most gold passages found; on a tie, the fewest changes),
and the report half was run once, for today and the chosen variant.

Tuning half: today 17, end matter flagged 17, plus header in keyword search 17, plus header in the
embedded text 15, both 16. Report half: today 14, end matter flagged 14. Flagging touched 5 of 664
passages and no gold passage. No published answer cites an end-matter passage.

## Decision

Nothing is released: no `header` column, no change to `fts`, no end-matter flag, no in-place upgrade of
the demo papers, and the worker keeps chunker v0. The release rule was that a change to search ships
only if it finds more of the right passages on questions it was not tuned on, and none did.

## How to read it

The finding is **no evidence it helps**, not "it hurts". The differences are one or two passages out of
24, from one run each. What is *not* known: dropping the author and affiliation lines from page 1 (it
changes passage ids, so it needs a new parse and was not part of the in-place test), and whether a
different header design would do better.

## Where the code is

The branch `experiment/chunker-v1` holds all of it: the owner's `chunking_v1.py` and tests, the
migration, the pipeline change, the in-place upgrade (`worker/litlens_worker/headers.py`) and the
experiment (`evals/header_experiment.py`). It is kept for reference and **is never merged**: its
migration and worker would not match what is deployed.

## Consequences

- The live threshold stays 0.84. Under the unchanged vectors the tuning half's best similarities are
  today's (answerable from 0.854, unanswerable up to 0.911, overlapping), so no other value is better.
- The next search question is where the missed gold passages rank (open item 23 in the decisions log).
