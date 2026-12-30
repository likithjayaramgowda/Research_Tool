# Paper cards, round 3: a support check, then one last draft

I read all 75 sentences against their passages (the sheet has 75, not 74). Nothing is approved for publishing yet. Nothing goes to hosted or main in this step.

## My verdicts
**Remove (19):**
- ARES: Data 1, Findings 1
- Dense X: Findings 1
- Ragas: Method 2, Limitations 1
- RAGBench: Method 1, Method 2
- RAGChecker: Findings 1
- Self-RAG: Method 1, Method 2, Data 2
- Seven Failure Points: Method 1, Findings 2, Limitations 1
- Who Validates: Data 2
- Rocky exoplanets: Method 1, Findings 1, Findings 2, Limitations 1

**Keep:** the other 56.

**Where I differ from you**
- **RAGChecker Findings 1: you marked it supported, and it is wrong.** It says RAGChecker beats RAGAS on Pearson and Spearman. In the cited Table 2, RAGAS has the higher Spearman for completeness (61.35 against 58.11).
- **Kept although you said "partly"**, because a short summary may leave these details out: ARES Findings 2, RAGChecker Data 1, Self-RAG Findings 1, SelfCheckGPT Data 1, Who Validates Data 1, Remote work Findings 2 (the abstract itself says "driven" and "invest").

## Why a prompt fix alone is not enough
19 of 75 sentences (25%) say something their passage doesn't, after two prompt versions, and the exoplanet card repeated the TRAPPIST-1 mistake with a rule against it. Students would get cards at that error rate. So add a second check and measure it on these 75 sentences before trusting it.

## 1. Support check (measure first)
- For each card, one structured call to a **different model** than the writer. It gets each sentence with only the passages that sentence cites, and returns for each: supported or not, plus a one-line reason. Not supported means any part is missing from the passages, given to the wrong thing, made more general, or contradicted by a number in a table. Tell it to check every number, every "all" or "both", and every comparison. If unsure: not supported.
- Test `gpt-oss-20b` and `qwen3.8-27b` on the 75 sentences above. Don't show them our verdicts. Report for each: how many of the 19 it catches, how many of the 56 good ones it wrongly removes, tokens and seconds per card. List every miss and every wrong removal.
- **Rule, fixed now:** use the check if a model catches at least 10 of the 19 and wrongly removes at most 6 of the 56. If both pass, take the one that catches more. If neither passes, don't add it, and report. No second tuning round on the same 75.
- If adopted: it runs after the code checks, inside the same charge and the same in-flight slot. If the checking model is busy or out of quota, make no card and say LitLens is busy: never save an unchecked card. Recheck the weight in `quota_settings` against the new token total.

## 2. card@3 (card@2 has been used, so add a version)
- Never join a number to a thing from another sentence (Self-RAG "150k").
- Cite the passage that states each part. If no passage states a part, leave that part out.
- In a comparison, name what it is against, and claim it only for the measures where the passage shows it.
- Findings: start with the paper's main result.
- A limitation is about this paper's own work, not the field, the technique or another model.

## 3. Night job, one run
- The support check on the 75 sentences, both models.
- New card@3 drafts for 6 RAG papers: ARES, Dense X, RAGBench, RAGChecker, Self-RAG, Seven Failure Points. Run the support check on them too, but show what it would remove instead of hiding it.
- Check the rolling cap per model first. If it doesn't fit, do the 75 first and the drafts the next night.

This is the last redraft for the demo. After it, bad sentences are removed by number and the rest is published.

## 4. Empty fields
"Not found in the passages LitLens read" would be untrue where a reviewer or the check removed the sentence. Use a different text for a removed field: "Left out: LitLens could not confirm it in the passages." Keep the old text for fields the model left empty.

## 5. Sheet
One new `docs/demo/cards-final-sheet.md` with only the 10 RAG papers: the kept sentences of Making RALMs Robust, Ragas, SelfCheckGPT and Who Validates, and the new drafts of the other six. Give each sentence its passages, your verdict and a tick box. For tables, check the actual cells. The exoplanet and remote-work cards are not published in this release.

Push the branch, then stop and report.
