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
substituted. **Run on 2026-12-14/15: see the result below.**

### The report half so far (baseline)

| | target | baseline |
|---|---|---|
| answerable questions answered | | 80% (16 of 20) |
| answers with every sentence fully supported | | 12 of 20 |
| faithfulness | ≥ 0.90 | 0.72 |
| abstention (strict) | ≥ 0.90 | 0.90 (0.80) |
| recall@10, all words | ≥ 0.85 | 0.50 |
| recall@10, any word (search only) | ≥ 0.85 | 0.58 |

### Result of the any-word run (2026-12-14 night, report half, [any-word.json](any-word.json))

| report half (20 answerable, 10 unanswerable) | baseline | any-word |
|---|---|---|
| answerable questions with every sentence fully supported | 12 | **14** |
| answerable questions answered | 16 | 16 |
| faithfulness | 0.72 | 0.885 |
| unanswerable handled correctly (refused, or false premise corrected with supported sentences) | 9 of 10 (0.9) | 9 of 10 (0.9) |
| unanswerable refused outright (strict) | 8 of 10 | 7 of 10 |

**Verdict (owner, 2026-12-15): better answers, so any-word search ships.** 14 is more than 12, and
the headline for unanswerable questions is tied. The one question that moved is U04 (Dense X on
German Wikipedia): it was refused, and is now answered with one sentence saying the study did not
test German Wikipedia, which the judge rated "partly" supported. The owner counts that as handled.
Read with care: one run, 20 answerable questions, a judge that is known to be generous. A32 and A40
went from "partly supported" answers to refusals, and A05 fell from supported to "partly". The
change is live as migration `20261218090000_hybrid_search_any_word` (ADR 0020).

## Threshold 0.84

`threshold-084.json` holds the only three questions whose outcome the change from 0.85 could
alter without already being refused by the model: the two near-misses it newly lets through
(U03, U08) were both refused by the model, and the answerable A22, refused today, was answered
with its one sentence supported.

## Chunker v1 (2026-12-28): no evidence it helps

Local, search only, no language model, no hosted writes. Gold passages found in the top 10 (any-word
search, the real search path with @-mentions), 24 per half. The passages are the exported v0
passages with their ids, so each variant changes only what sits beside them. Files:
[header-experiment-tune.json](header-experiment-tune.json),
[header-experiment-report.json](header-experiment-report.json). The code is on the branch
`experiment/chunker-v1` (never merged); the reasoning is in [ADR 0028](../../docs/adr/0028-chunker-v1-not-adopted.md).

| variant | tuning half | report half |
|---|---|---|
| a. today | 17 | 14 |
| b. end matter flagged (5 of 664 passages) | 17 | 14 |
| c. b + header in keyword search only | 17 | not run |
| d. b + header in the embedded text only | 15 | not run |
| e. b + both | 16 | not run |

The rule, set before any number was seen: choose on the tuning half by most gold found, fewest
changes on a tie (so b), then run the report half once, for today and the chosen variant only.

- **b is the same as today on both halves.** No question went from found to missed, and no gold
  passage was flagged.
- **The header in the embedded text found fewer on the tuning half** (d: lost A27, A33 and A37's
  second passage, gained A39; e: lost the same three, gained A37's first and A39). The gaps are 1 to
  2 passages of 24: that is "no evidence it helps", not "shown to hurt".
- **Not measured:** dropping author and affiliation lines from page 1, which changes passage ids and
  needs a new parse; and the comparison questions on their own are 4 of 8 in a, b and c.
- **Threshold:** under b the vectors are today's, so the tuning half's best similarities are today's:
  answerable from 0.854, unanswerable up to 0.911, overlapping. 0.84 stays.
- **The live threshold is 0.84** (the code default; no `LITLENS_MIN_SIMILARITY` on Vercel, checked
  2026-12-28). The runs above that say 0.85 (baseline, 20b-first, top5, any-word) ran at 0.85 and keep
  that label; `evals/runner.py` now takes new configurations' default from the code.
