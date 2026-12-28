# Chunker v1: follow-ups after the negative result (owner, 2026-12-28)

Negative result accepted. Skip Part B, including the migration.

1. Commit all of Part A to a branch `experiment/chunker-v1` and push it. Never merge it.
2. On main, restore build.py, pipeline.py, store.py and everything else Part A changed in the worker, core and supabase/. Reverting build.py alone is not enough: pipeline.py would still embed the header. Confirm that main's worker, core and supabase/ match bb5de95, and reset the local database to main's migrations.
3. Commit to main through a green branch: the two result JSON files, a short section in evals/results/README.md, an ADR for the negative result (naming the experiment branch), and the saved prompts. Say "no evidence it helps", not "harmful": the differences are 1-2 passages of 24. No end-matter release.
4. Fix the stale 0.85 default in evals/runner.py by importing DEFAULT_MIN_SIMILARITY. Results already recorded at 0.85 keep that label. I'll save the updated decisions log over the repo copy myself; include it if it's there.
5. Account-menu test: try getByRole("button", { name: /^Account/ }) without the first-button workaround, using the 40-parallel-run setup that reproduced the failure, at least 5 times. If it never fails, keep it and remove the workaround. Otherwise restore the workaround.
6. Diagnose the misses. Local, no Groq, tuning half only, today's search. For each of the 7 missed gold passages give: the question, whether it is a comparison, its keyword rank, meaning rank and fused rank with the candidate limit lifted (within its paper for @-questions), and what took its place. Also give recall at 10, 20, 30 and 50 with candidates raised to match. Don't open the report half's misses. Sort the 7 by cause and recommend one fix, or none. Don't build it.

One report at the end.
