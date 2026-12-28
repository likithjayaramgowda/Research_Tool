# More places per named paper for comparison questions (experiment, 2026-12-28)

**Not adopted.** Main keeps 5 places per paper. The report half found no more gold passages, so
the release rule was not met; the code stays on `experiment/per-paper-places`, never merged.

Branch `experiment/per-paper-places`; not on main, nothing hosted. Local search only, no model.
Recall counts gold passages found among the comparison questions' (two or more @-papers) places,
after the source-length cap, 8 gold passages in each half.

| Places per paper | Tuning half | Found beyond today |
|---|---|---|
| 5 (today) | 4/8 | none |
| 6 | 4/8 | none (same passages) |
| 8 | 6/8 | A37#1, A39#1 |
| 10 | 6/8 | A37#1, A39#1 |

Report half, run once after fixing 8: **today 4/8, new 4/8, the same four passages** (A34#1, A38#1,
A40#1, A40#2). The release rule (the report half finds more) is not met, so no answer run was made.

The 18,000-character cap on source text cut A33#1, A37#1 and A39#1 away at 8 per paper, so the
experiment also raises it to 24,000 for comparisons. Prompt size at 8 per paper and 24,000
characters, largest of the 8 comparison questions: 6,958 tokens in (at 0.25 tokens a character,
the highest of 17 measured questions; median 0.216) plus 800 out.
