# Results: 2026-12-11

Golden set `cca1f1c16ae4` (signed off), prompt answer@4, provider Groq, judge qwen.

| | target | baseline (120b first, top 10) | 20b first | top 5 (mixed models) |
|---|---|---|---|---|
| answerable questions answered | | 82.5% | 62.5% | 80% |
| faithfulness (fully supported) | ≥ 0.90 | 0.72 | 0.63 | 0.75 |
| citation accuracy | ≥ 0.90 | withheld | withheld | withheld |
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
  handled, top 5 against top 10 was: faithfulness 0.80 vs 0.79, the same share answered,
  44% fewer input tokens. Those 35 include only 6 unanswerable ones.
- **The judge is generous.** On [10 answers](baseline-judge-check.md), Claude's check disagreed
  with it on 3 of 13 sentences, each time because the judge accepted too much. No person has
  checked them yet.
- **Citation accuracy is withheld** until a person has checked the judge.
- Each configuration ran once.

## Next: any-word search on the report half

Written before the run. The [report half](../../docs/eval/golden.md) is 20 answerable and 10
unanswerable questions. Any-word search (everything else as the baseline: 120b only, top 10,
threshold 0.85) is compared with the baseline's answers to the same 30.

It counts as **better answers** only if both hold:
1. more of the 20 answerable questions get an answer whose every sentence the judge finds fully
   supported;
2. no fewer of the 10 unanswerable questions are handled correctly.

**Status, 2026-12-11:** not run yet. 120b's daily quota was used up; no other model was
substituted.

### The report half so far (baseline)

| | target | baseline |
|---|---|---|
| answerable questions answered | | 80% (16 of 20) |
| answers with every sentence fully supported | | 12 of 20 |
| faithfulness | ≥ 0.90 | 0.72 |
| abstention (strict) | ≥ 0.90 | 0.90 (0.80) |
| recall@10, all words | ≥ 0.85 | 0.50 |
| recall@10, any word (search only) | ≥ 0.85 | 0.58 |

## Threshold 0.84

`threshold-084.json` holds the only three questions whose outcome the change from 0.85 could
alter without already being refused by the model: the two near-misses it newly lets through
(U03, U08) were both refused by the model, and the answerable A22, refused today, was answered
with its one sentence supported.
