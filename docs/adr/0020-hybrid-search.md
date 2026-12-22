# 20. Hybrid search: Likith's SQL, rank fusion, the exclusions, and refusing before the AI

Date: 2026-12-07
Status: Accepted (slice 2.1 and 2.3). Implements D34. The `chunks` policy change in section 5 was
approved by the owner on 2026-12-07 and is applied (migration `20261207100000`).

## Context
A question needs the passages most likely to answer it. Keywords find exact terms ("RAGAS",
"ARES"); meaning (gte-small embeddings) finds paraphrases. Neither alone is enough. Likith wrote
the SQL (`public.hybrid_search`); this slice installs it with the smallest changes the real schema
forces and tests it.

## 1. What the function does
* A **keyword** list (`websearch_to_tsquery('english')`, ranked by `ts_rank_cd`) and a **meaning**
  list (cosine distance, `<=>`) are each cut to the best `candidates` (20).
* They are joined with a **full outer join** and scored by **reciprocal rank fusion**:
  `1/(k + keyword_rank) + 1/(k + meaning_rank)`, `k = 60`, with `coalesce(…, 0)` on each side so a
  chunk found by only one list still scores.
* It returns `match_count` (10) rows with both ranks, the meaning similarity (1 = same meaning)
  and the fused score.

**Why rank fusion and not adding scores.** `ts_rank_cd` is unbounded and depends on document
length; cosine similarity sits between 0.7 and 1 for almost everything. Adding them lets one list
drown the other. Positions are comparable; scores are not. The worked example (keyword C7, C2, C9;
meaning C2, C5, C7 gives C2, C7, C5) is a test, and "add raw scores" is a mutant that test kills.

## 2. The exclusions (all four are tested by removing them)
Only chunks that are `embedding is not null`, `status = 'ready'`, `not is_reference`, and inside
the **one collection passed in** are searched. A processing paper has half-built chunks; reference
lists match every question about the topic they cite and answer none; a null embedding cannot be
ranked by meaning. The function is `security invoker`: row-level security decides what a caller
may see, so another student's collection returns nothing and the demo is searchable only when its
id is passed. `grant execute` goes to `authenticated` only (anonymous demo sessions are
`authenticated` too). The pgTAP guard still counts exactly **two** `security definer` functions.

## 3. Changes to Likith's SQL (every one, in the migration's own comments)
* `SCHEMA 1`: `vector(384)` is written `extensions.vector(384)`: the function runs with an empty
  `search_path`, and pgvector lives in the `extensions` schema here.
* `SCHEMA 2`: `<=>` is written `operator(extensions.<=>)` (three places), for the same reason.
* **Added**: `revoke execute … from public, anon` and `grant execute … to authenticated`
  (Postgres grants new functions to everyone by default).
Everything else (`is_reference`, `status = 'ready'`, `'english'`, his comments) matched the schema.

## 4. Refuse before the AI, and why N is a setting
* If the best `meaning_similarity` is below `min_similarity`, the API answers "I can't find this in
  your papers" and **never calls the model**. This costs no AI tokens, is deterministic, and is
  the cheapest honest refusal. It is a similarity floor, not a promise: a topic-adjacent question
  can clear it, and then the verifier and the prompt ("say the sources do not…") do the work.
* **Starting value 0.85**, measured locally on five RAG papers (319 chunks) and 16 questions:
  answerable 0.874 to 0.947; on-topic but not covered 0.789 to 0.868; off-topic 0.755 to 0.784.
  0.85 keeps all eight answerable questions (margin 0.024) and stops all off-topic ones and half
  the near ones. The margin is thin and the sample small, so it is a **starting** value. Slice 2.5
  tunes it on the golden unanswerable questions. `LITLENS_MIN_SIMILARITY` overrides it.
* **Now 0.84** (2026-12-11, owner's decision after slice 2.5). On the 60 golden questions 0.85
  wrongly refused one answerable question; 0.84 refuses none and still stops every off-topic one.
  The two near-misses it lets through were refused by the model.
* **N (chunks sent, default 10)** is a setting (`LITLENS_TOP_N`) because 2.5 compares 5 against 10:
  more passages raise recall and cost; the real run showed 2.5K to 3.5K tokens in per question.

## 5. Performance, and a proposal that needs the owner
Measured locally (30 papers, about 2,300 chunks among 26,000): about **180 ms per call**.
* HNSW is **not** used. The `eligible` CTE is referenced three times so Postgres materialises it,
  and a scan of the ~2,300 eligible rows takes about 1.5 ms. That is fine, and arguably better: an
  index scan over the whole table followed by a collection filter can return fewer than 20 rows
  for a small library.
* The 180 ms is **row-level security**: the `chunks` policy calls two `security definer`
  functions per row (about 170 ms of it).
* **Applied (owner approved):** `using (exists (select 1 from public.papers p where p.id =
  chunks.paper_id))`, which lets the `papers` policy do the work once, set-based. Measured: about
  **14.5 ms** instead of about 180 ms, with an identical visible set.
* **Why the visible set is identical.** Old rule: the paper's collection is the demo or is owned by
  the caller. The `papers` policy: the collection is owned by the caller or has no owner. The
  `collections` check constraint says a collection has no owner exactly when it is the demo, and
  `signed_in_uid()` is null for anonymous sessions in both. This is argued here and **proved on
  data** by `supabase/tests/database/chunks_policy.test.sql`: for an owner, another student, an
  anonymous session carrying the owner's user id, and a student with no library, the old rule is
  evaluated over every chunk (as the table owner, with that caller's claims) and compared with
  what the `authenticated` role really gets. The sets are also checked to be what they should be,
  so "equal" cannot mean "equally empty".
* **Mutation tests** (each applied to the local database, then the file run):

  | Mutant | Checks that fail |
  |---|---|
  | chunks: `using (true)` | 17 |
  | chunks: uncorrelated `exists` | 17 |
  | chunks: wrong join column | 18 |
  | chunks: demo branch dropped (own papers only) | 18 |
  | chunks: `to authenticated, anon` | 1 |
  | chunks: the old per-row functions back | 1 |
  | chunks: ready papers only | 5 |
  | papers: demo branch dropped | 18 |
  | papers: `auth.uid()` for `signed_in_uid()` | 1 (the layer test) |
  | papers: any visible collection | 3 |
  | collections: demo branch dropped | 15 |
  | chunks: an extra `auth.uid()` or demo condition | **none**: equivalent |

  The one survivor only narrows rows the `papers` policy has already filtered, so it behaves the
  same. The `chunks` policy is therefore **only as safe as the `papers` policy**.
* **The layers are tested one at a time.** The `collections` policy also hides other people's rows,
  so it **masked** the `auth.uid()` mutant of the `papers` policy: masked, not equivalent. The test
  file now relaxes the `collections` policy to `using (true)` inside its transaction and checks that
  `papers` and `chunks` still hide the owner's rows from another student and from an anonymous
  session carrying the owner's id.
* **The demo is not vacuous:** the anonymous session and a student with no library see exactly
  the demo collection's chunks, over the whole database, and there is at least one (2.6 needs it).
* **Hosted** (2026-12-07): `supabase/checks/hosted_structure.sql` checks 23 (`hybrid_search` is
  `security invoker`) and 24 (the one `chunks` policy is the new one) passed with the other 22.
* The hosted timing script is `supabase/checks/hybrid_search_timing.sql`.

## Consequences
* The search is tested with 18 database tests and 6 through PostgREST; nine mutants of it are
  killed (each exclusion dropped, `security definer`, summed scores, missing `coalesce` on either
  side, a join that is not a full outer join).
* A calibration run needs real papers and the local worker (`scripts/real_run.py`).

## Change, 2026-12-15: the keyword half matches any word

Decided by Likith Jayaram Gowda after the any-word run on the held-out half (see
`evals/results/README.md`). With `websearch_to_tsquery` every stemmed word of a question had to be
in a passage for the keyword list to find it, which natural questions rarely satisfy. The keyword
query is now the same stemmed words joined with OR
(`cast(replace(plainto_tsquery('english', query_text)::text, '&', '|') as tsquery)`), still ranked
by `ts_rank_cd`, so passages with more matching words come first. Held-out half: answers with every
sentence fully supported 12 → 14 of 20, faithfulness 0.72 → 0.885, unanswerable handled correctly
9 of 10 both times. Recall of the gold passage at 10 over all 40 answerable questions: 0.52 → 0.65.
Migration `20261218090000_hybrid_search_any_word` (hosted before the code, D32); one line of the
function changes and its arguments and grants do not. Quotes, `or` and a leading minus in a question
are no longer operators. Tests: `supabase/tests/database/hybrid_search_any_word.test.sql`;
hosted check 36.

## Change, 2026-12-22: every tie is broken by chunk id

Four orderings in `hybrid_search` could tie, and Postgres gives tied rows no defined order: the
keyword rank (equal `ts_rank_cd`, common since any word matches), the meaning rank (identical
vectors, rare), the fused score (a passage 1st by keyword and 2nd by meaning scores exactly what one
2nd and 1st does, so common), and the order within a paper that decides the even split between
@-mentioned papers. Each now ends in the chunk id. Both lists are also cut with
`order by rank limit candidates`, and rank is unique, so which passages survive the cut is fixed.
It showed in CI: the test PDF's pages match a question equally, and the page cited first changed
from run to run.
Migration `20261222090000_hybrid_search_tie_break` (hosted before the code, D32); five lines of the
function change, its arguments and grants do not. The HNSW index is not used by this function either
way (`CTE Scan on eligible` in the plan); hosted mean time over 40 searches as a visitor: about
8 ms before and after.
Measured on the 19 published demo questions against hosted, before and after: 16 return the same
ten passages in a different order, 6 swap one passage of the ten for another, none loses a passage
that its published answer cites. Tests: `supabase/tests/database/hybrid_search_tie_break.test.sql`
(13; the previous function fails 12 of them); hosted check 37.
