-- Slice 2.1: hybrid search (D34).
--
-- The function below is Likith Jayaram Gowda's own hand-written design (D16), worked out on
-- 2026-12-06 and kept as he wrote it, comments included. Only what the real schema forces was
-- changed, and each change is marked "SCHEMA:" so it can be found and checked:
--
--   SCHEMA 1  `vector(384)` is `extensions.vector(384)`. pgvector is installed in the
--             `extensions` schema here, and the function has an empty search_path.
--   SCHEMA 2  `<=>` is written `operator(extensions.<=>)`, for the same reason: with an empty
--             search_path an operator is found only if it is named with its schema.
--   ADDED     the execute grants at the end (nothing in the body changes): the function is
--             callable by signed-in and anonymous demo sessions (both are the `authenticated`
--             role) and not by the bare `anon` key, the way record_usage is.
--
-- Everything else (table, column, status and flag names, the 'english' text-search
-- configuration of chunks.fts, the 384 dimensions) already matched the schema.
--
-- Additive for D32: a new function; nothing the deployed code calls changes.
-- Not a second security definer function (D22): it is `security invoker`, and the pgTAP guard
-- in supabase/tests/database/rls_structure.test.sql still counts exactly two.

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
create or replace function public.hybrid_search(
  query_text      text,
  query_embedding extensions.vector(384),   -- SCHEMA 1: was vector(384)
  collection      uuid,
  match_count     int default 10,   -- how many results come back (D34: top 10)
  candidates      int default 20,   -- how many each search contributes before combining
  rrf_k           int default 60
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
    order by rank
    limit candidates
  ),
  meaning as (
    select e.id,
           row_number() over (order by e.embedding operator(extensions.<=>) query_embedding) as rank,   -- SCHEMA 2
           1 - (e.embedding operator(extensions.<=>) query_embedding) as similarity                     -- SCHEMA 2
    from eligible e
    order by e.embedding operator(extensions.<=>) query_embedding                                      -- SCHEMA 2
    limit candidates
  )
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
  order by rrf_score desc
  limit match_count;
$$;

-- ADDED: who may call it. Signed-in and demo sessions are both `authenticated`; the bare anon
-- key has no session and no policy on chunks, so it could only ever get an empty answer.
revoke execute on function public.hybrid_search(text, extensions.vector, uuid, int, int, int)
  from public, anon;
grant execute on function public.hybrid_search(text, extensions.vector, uuid, int, int, int)
  to authenticated;
