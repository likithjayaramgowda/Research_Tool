# Results: 2026-12-11

Golden set `cca1f1c16ae4` (signed off), prompt answer@4, provider Groq, judge qwen.

| | target | baseline (120b first, top 10) | 20b first | top 5 (mixed models) |
|---|---|---|---|---|
| answerable questions answered | | 82.5% | 62.5% | 80% |
| faithfulness (fully supported) | ≥ 0.90 | 0.72 | 0.63 | 0.75 |
| citation accuracy | ≥ 0.90 | 1.00 | 0.97 | 0.93 |
| abstention | ≥ 0.90 | 0.95 | 0.95 | 0.85 |
| abstention, strict | | 0.85 | 0.95 | 0.75 |
| median first token (not end to end) | < 4 s | 0.6 s | 0.6 s | 0.5 s |

Recall of the gold passage (no language model), target ≥ 0.85 at 10:

| keyword search | top 5 | top 10 |
|---|---|---|
| all words (today) | 0.40 | 0.52 |
| any word (eval only) | 0.52 | 0.65 |

## Read these with care
- **The top-5 column is not a fair comparison.** 120b's daily quota ran out partway: 28 answers
  came from 120b, 20 from 20b and 5 from qwen. On the 35 questions that 120b or the search alone
  handled, top 5 against top 10 was: faithfulness 0.80 vs 0.79, citation accuracy 0.91 vs 1.00,
  the same share answered, 44% fewer input tokens. Those 35 include only 6 unanswerable ones.
- **The judge is generous.** On [10 answers](baseline-judge-check.md), Claude's check disagreed
  with it on 3 of 13 sentences, each time because the judge accepted too much. No person has
  checked them yet.
- Each configuration ran once.
