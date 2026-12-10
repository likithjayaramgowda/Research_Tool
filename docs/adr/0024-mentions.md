# 24. @-mentions: asking particular papers

Date: 2026-12-10. Status: accepted. Slice 2.8 (D37).

## Context

A global top 10 can be filled by one paper, so a comparison may never see the other side. A
student needs to say which papers a question is about.

## Decisions

1. **`hybrid_search` takes `only_papers` and `per_paper`** (Likith Jayaram Gowda's SQL). The
   filter is inside both searches, before each picks its candidates. With two or more papers,
   results are ranked within each paper and `per_paper` are kept from each. It stays
   `security invoker`: the filter only narrows what row-level security already allows.
2. **Ten places, split evenly:** one paper gets 10; two to five get 5, 3, 2, 2. At most five.
3. **With two or more papers each search contributes 200 candidates, not 20.** The two lists are
   shared by the named papers, so one paper can take all of them and leave another with nothing
   to rank, whatever its quota.
4. **A paper is judged by its closest passage, looked up separately.** The same function with no
   keyword text and `per_paper = 1` returns each named paper's closest passage. The passages
   that win places are ranked by both searches and often do not include it.
5. **A paper with nothing above the minimum similarity is left out and named** beside the answer.
   If none of them has anything, it is the ordinary refusal and no model is called.
6. **The API checks the ids before charging:** each must be a ready paper in the collection being
   asked. Row-level security alone would let a demo paper be named in a library question. Another
   student's paper and a missing one get the same reply.
7. **Choosing a paper puts its short name in the question and adds a chip.** The chip is what
   narrows the search; the name keeps the sentence readable ("How does ARES differ from
   RAGChecker?"), which both the search and the model need.

## Measured (2026-12-10, local, the ten demo PDFs parsed by Docling)

560 paper-slots: 10 questions, each over 12 pairs, 4 triples and 4 sets of five.

| Candidates per search | Papers short of their places | Closest passage not in its places | Wrongly "nothing relevant" if judged by its places |
|---|---|---|---|
| 20 | 117 | 95 | 9 |
| 40 | 34 | 74 | 10 |
| 60 | 13 | 73 | 14 |
| 100 | 2 | 79 | 20 |
| 200 | 0 | 94 | 25 |

With the separate look-up, the closest passage matched in 560 of 560.

"How is consistency between sampled responses used to detect hallucination?" asked of
SelfCheckGPT and Ragas: 9 passages and 1 without the quota, 5 and 5 with it.

## Consequences and limits

- Two searches instead of one when two or more papers are named.
- 200 candidates covered every case here; very long documents could still fall short.
- The minimum similarity (0.85, a starting value) decides more with mentions: "How does each
  judge faithfulness?" asked of ARES and RAGChecker is refused, because neither paper reaches
  it. Slice 2.5 tunes it.
- `per_paper` left null with two or more papers returns nothing. The API always sends it.
- Mentions help depth on one paper and comparisons of a few. Questions about the whole library
  stay with paper cards (3.1) and Gap Check (3.4).
