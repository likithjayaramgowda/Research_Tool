-- Slice 2.8: @-mentions (D37). hybrid_search can be narrowed to chosen papers.
--
-- The two additions are Likith Jayaram Gowda's SQL (docs/prompts/2.8-mentions.md), fitted into
-- the function from 20261207090000_hybrid_search.sql with his comments kept. What the real
-- function forced is marked "SCHEMA:":
--
--   SCHEMA 3  his filter is written on `c.paper_id`; inside the two searches the table is the
--             `eligible` rows, called `e`.
--   SCHEMA 4  `select *` also returns `rank_in_paper`, which is not one of the function's
--             columns, so the six columns are named.
--
-- Also changed: the combined list is now the `fused` step his ranking reads from.
--
-- The old function has to be DROPPED first. Postgres would otherwise keep both (a different
-- argument list makes a second function), and the API could not tell which one a call means.
-- Dropping and creating happen in one transaction, so no caller ever finds it missing.
--
-- Additive for D32: both new inputs have defaults, so the code deployed today, which passes the
-- first six by name, gets exactly the results it got before.

drop function public.hybrid_search(text, extensions.vector, uuid, int, int, int);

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
create function public.hybrid_search(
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
         websearch_to_tsquery('english', query_text) q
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
     or r.rank_in_paper <= per_paper
  order by r.rrf_score desc
  limit match_count;
  -- 3. Security is unchanged: security invoker, so RLS still decides what the
  --    caller can see. This filter only narrows the search.
$$;

-- Who may call it (the same grants as before; dropping the function dropped them).
revoke execute on function
  public.hybrid_search(text, extensions.vector, uuid, int, int, int, uuid[], int)
  from public, anon;
grant execute on function
  public.hybrid_search(text, extensions.vector, uuid, int, int, int, uuid[], int)
  to authenticated;
