# Any-word search migration, and the eval cap

> Yes, it passes: 14 > 12 fully supported, and the unanswerable headline is tied; U04's honest answer
> counts as handled. Prepare the any-word migration with Likith's comment explaining why (the
> all-words rule rarely matched natural questions; held-out half 12 → 14 fully supported,
> faithfulness 0.72 → 0.885). Migration to hosted first (D32), release through a branch, commit
> evals/results/any-word.json. Also fix the eval cap so it counts all eval tokens per model across
> any rolling 24 hours, not per sitting. Tonight's redraft goes ahead as planned.
