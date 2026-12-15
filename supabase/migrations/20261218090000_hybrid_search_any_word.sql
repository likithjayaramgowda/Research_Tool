-- Slice 2.x follow-up: the keyword half of hybrid_search matches ANY word of the question, not
-- every word.
--
-- Why (Likith Jayaram Gowda's decision, 2026-12-15): the all-words rule rarely matched natural
-- questions. A student writes "How does Ragas estimate whether an answer is relevant?", and a
-- passage had to contain every one of those stemmed words for the keyword list to find it at all,
-- so for most real questions the keyword half returned nothing and only the meaning half worked.
-- With any word, ts_rank_cd still puts the passages with the most (and the rarest) matching words
-- first. Measured on the held-out half of the golden questions (evals/results/any-word.json against
-- baseline.json, same model, top 10, threshold 0.85): answers with every sentence fully supported
-- went from 12 to 14 of 20, and faithfulness from 0.72 to 0.885. Unanswerable questions handled
-- correctly: 9 of 10 both times (one more is now answered, honestly: "not tested on German").
--
-- What is lost: websearch_to_tsquery understood "quoted phrases", "or" and a leading minus.
-- plainto_tsquery ignores those, and the API never relied on them.
--
-- The function is Likith Jayaram Gowda's (D34, D37), unchanged except for the one line marked
-- CHANGED. Same arguments, so `create or replace` keeps its grants. Additive (D32): the code
-- deployed before this keeps working, it simply finds more passages.

-- hybrid_search (D34). Written by Likith Jayaram Gowda.
-- Two searches, combined by position (Reciprocal Rank Fusion):
--   keyword search finds exact words, names, acronyms and numbers ("ARES", "KILT", "BM25");
--   meaning search finds the same idea in different words ("grade" vs "evaluators").
-- Their scores are on different scales, so they can't be added. Positions can:
-- each chunk scores 1 / (rrf_k + position) in each list, and the scores are summed.
-- With rrf_k = 60, appearing in BOTH lists matters much more than 1st vs 3rd in one.
--
-- security invoker: the caller's own RLS applies (D31), so another student's
-- papers can never be returned even if their collection id is passed in.
--
-- @-mentions (D37), Likith Jayaram Gowda.
-- New optional inputs:
--   only_papers uuid[] default null   -- null = whole collection, as before
--   per_paper   int    default null   -- places per paper when 2+ papers are named
create or replace function public.hybrid_search(
  query_text      text,
  query_embedding extensions.vector(384),   -- SCHEMA 1: was vector(384)
  collection      uuid,
  match_count     int default 10,   -- how many results come back (D34: top 10)
  candidates      int default 20,   -- how many each search contributes before combining
  rrf_k           int default 60,
  only_papers     uuid[] default null,   -- null = whole collection, as before
  per_paper       int default null       -- places per paper when 2+ papers are named
)
returns table (
  chunk_id           uuid,
  paper_id           uuid,
  keyword_rank       int,     -- null if keyword search didn't find it
  meaning_rank       int,     -- null if meaning search didn't find it
  meaning_similarity float,   -- 1 = same meaning; the API refuses below a minimum (D34)
  rrf_score          float
)
language sql
stable
security invoker
set search_path = ''
as $$
  with eligible as (
    -- Never searched (D34):
    --   other students' papers   -> RLS (security invoker)
    --   the demo, when asking about your own library -> only one collection is searched
    --   papers still processing  -> only 'ready' papers; half-embedded papers would
    --                               make the two lists disagree for no good reason
    --   References sections      -> cited titles would look like the paper's own claims
    select c.id, c.paper_id, c.fts, c.embedding
    from public.chunks c
    join public.papers p on p.id = c.paper_id
    where p.collection_id = collection
      and p.status = 'ready'
      and not c.is_reference
      and c.embedding is not null
  ),
  keyword as (
    select e.id,
           row_number() over (order by ts_rank_cd(e.fts, q) desc) as rank
    from eligible e,
         -- CHANGED (2026-12-15): any word may match, not every word. The same stemmed words,
         -- joined with OR instead of AND. Written as cast() because it sits in a FROM clause,
         -- where "::tsquery" is a syntax error.
         cast(replace(plainto_tsquery('english', query_text)::text, '&', '|') as tsquery) q
    where e.fts @@ q
      -- 1. The filter goes INSIDE both searches, before each picks its top results.
      --    Filtering the fused list afterwards would let other papers take the
      --    places first, so a mentioned paper could end up with no passages.
      --    (Add this line to the WHERE of the keyword search and of the meaning search.)
      and (only_papers is null or e.paper_id = any(only_papers))   -- SCHEMA 3
    order by rank
    limit candidates
  ),
  meaning as (
    select e.id,
           row_number() over (order by e.embedding operator(extensions.<=>) query_embedding) as rank,   -- SCHEMA 2
           1 - (e.embedding operator(extensions.<=>) query_embedding) as similarity                     -- SCHEMA 2
    from eligible e
    where (only_papers is null or e.paper_id = any(only_papers))   -- SCHEMA 3: the same filter
    order by e.embedding operator(extensions.<=>) query_embedding                                      -- SCHEMA 2
    limit candidates
  ),
  fused as (
  select coalesce(k.id, m.id)                          as chunk_id,
         e.paper_id,
         k.rank::int                                   as keyword_rank,
         m.rank::int                                   as meaning_rank,
         m.similarity                                  as meaning_similarity,
         coalesce(1.0 / (rrf_k + k.rank), 0)
       + coalesce(1.0 / (rrf_k + m.rank), 0)           as rrf_score
  from keyword k
  full outer join meaning m on m.id = k.id
  join eligible e on e.id = coalesce(k.id, m.id)
  )
  -- 2. With two or more papers, each paper gets its own places: rank the fused
  --    results within each paper and keep the best per_paper from each, so one
  --    paper's wording can't crowd out another.
  , ranked_in_paper as (
    select f.*,
           row_number() over (partition by f.paper_id order by f.rrf_score desc) as rank_in_paper
    from fused f
  )
  select r.chunk_id, r.paper_id, r.keyword_rank, r.meaning_rank,   -- SCHEMA 4: was select *
         r.meaning_similarity, r.rrf_score
  from ranked_in_paper r
  where only_papers is null
     or cardinality(only_papers) = 1
     -- FIX (2026-12-10, after review): with two or more papers and no per_paper, the test
     -- below compared with NULL, which is never true, so the search returned NOTHING. A missing
     -- per_paper now means the even split of the places: 10 places for 3 papers is 3 each, and
     -- never fewer than 1.
     or r.rank_in_paper <= coalesce(per_paper, greatest(match_count / cardinality(only_papers), 1))
  order by r.rrf_score desc
  limit match_count;
  -- 3. Security is unchanged: security invoker, so RLS still decides what the
  --    caller can see. This filter only narrows the search.
$$;
