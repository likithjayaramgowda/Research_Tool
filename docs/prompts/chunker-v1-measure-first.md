# Chunker v1: measure first, release only if it helps

Two files are in ~/Downloads: `chunking_v1.py` and `test_chunking_v1.py`. Copy them to `packages/core/src/litlens_core/` and `packages/core/tests/`. This is Likith's piece (D16), so don't rewrite its rules. If something is wrong, say so in the report. Save this prompt in `docs/prompts/`.

**What it does.** v1 keeps v0's chunk sizes. It flags end matter (acknowledgements, funding, data availability and so on) with `is_reference`, drops author and affiliation lines from page 1, and gives each chunk a header, "title — section". The header goes in full into keyword search at a low weight, and shortened (at most 30 tokens) into the embedded text. `chunks.text` never contains the header.

## Part A. Build and measure (local only, no Groq, no hosted writes)

1. **Migration, not pushed.** Add `chunks.header text not null default ''`. Change `fts` to
   `setweight(to_tsvector('english'::regconfig, text), 'A') || setweight(to_tsvector('english'::regconfig, header), 'D')`.
   Use Postgres 17's `alter column ... set expression` if it works here. Make `replace_chunks` accept `header` and treat a missing one as ''. Update the `is_reference` comment, because it now also covers end matter.
2. **Pipeline.** Use `ChunkerV1`. Move the arXiv lookup before embedding, so the header uses the title the paper ends up with. Embed `embedding_text(...)`, store `header(...)`, and keep `text` as the passage alone.
3. **In-place upgrade script** for papers already processed: dry by default, `--write` to write. It uses only stored rows (no parsing, no Modal), keeps every chunk id and text, fills `header`, re-embeds, flags end matter, and sets `chunker_version = 'v0+header'`. It must never flag a chunk that a published answer cites; list any such chunk instead.
4. **Recall only**, on a local copy of the 10 RAG papers, with today's any-word search and top 10. Compare:
   - a. today
   - b. end matter flagged
   - c. b + header in keyword search only
   - d. b + header in embedded text only
   - e. b + both

   Choose using the **tuning half** only. Then run the **report half** once, for a and the chosen variant. Report recall@10 for both halves, the comparison questions separately, and every question that went from found to missed. Confirm that no gold passage got flagged.
5. **Similarity threshold.** Headers change the scores, so 0.84 may no longer be right. On the tuning half, show the best similarity for answerable and unanswerable questions under the chosen variant, and propose a value.
6. **Published answers.** For the 19 published demo questions, list any cited passage that would be flagged. Expect none.

**Stop and report.** Release only if the chosen variant finds more gold passages than today on the report half and no cited passage is lost. If it doesn't, say so plainly; a negative result is fine.

## Part B. Only after approval
Migration to hosted first (D32), then the worker, the threshold, and the in-place upgrade of the 30 demo papers. Students' existing papers stay as they are for now. ADR for chunker v1.

## Also answer, one line each
- Your last report said the threshold is 0.85, but the code default is 0.84 (`answer/settings.py`). Which value is live in production? Check for a Vercel environment variable.
- The duplicate account button: Next.js streams server-rendered content into a hidden element before moving it into place, which could explain it. Spend at most 20 minutes checking whether a visitor or a screen reader could ever meet both buttons. If not, leave it.
