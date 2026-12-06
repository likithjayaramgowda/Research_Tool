-- How long does hybrid_search take on the HOSTED project, as a real student would call it?
--
-- Paste this into the Supabase dashboard's SQL editor (Run as postgres), or run it with
--   supabase db query --remote -f supabase/checks/hybrid_search_timing.sql
-- It changes nothing: it only reads, inside a transaction that is rolled back. The editor shows
-- the result of the LAST statement, so the last one is the one that matters ("Execution Time").
--
-- It uses your own library: the owner with the most embedded chunks, one of their chunks'
-- embeddings as the "question" (so the meaning search has a perfect match) and a word taken from
-- that chunk as the keyword. It then becomes that owner (the `authenticated` role plus their id),
-- because the `postgres` role skips row-level security, and RLS is most of the cost: without it
-- the number would be flattering and wrong.
--
-- Run it three times and read the last "Execution Time": the first run warms the caches.
-- Locally, 30 papers (2,300 chunks) among 26,000 took about 180 ms with the chunks policy that
-- calls two functions per row, and about 15 ms with a set-based policy (see ADR 0020).
begin;

select set_config('request.jwt.claims',
  json_build_object('sub', best.owner_id, 'role', 'authenticated', 'is_anonymous', false)::text, true)
from (
  select col.owner_id
    from public.chunks c
    join public.papers p on p.id = c.paper_id
    join public.collections col on col.id = p.collection_id
   where c.embedding is not null and col.owner_id is not null
   group by col.owner_id order by count(*) desc limit 1
) best;

set local role authenticated;

explain (analyze, buffers, summary on)
select count(*)
  from (
    select c.embedding as e, p.collection_id as coll,
           split_part(c.text, ' ', 5) as word
      from public.chunks c join public.papers p on p.id = c.paper_id
     where c.embedding is not null and not c.is_reference and p.status = 'ready'
     limit 1
  ) q,
  lateral public.hybrid_search(q.word, q.e, q.coll, 10, 20, 60);

rollback;
