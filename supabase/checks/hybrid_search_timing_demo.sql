-- How long does hybrid_search take on the HOSTED demo library, as a visitor would call it?
--
--   supabase db query --linked -f supabase/checks/hybrid_search_timing_demo.sql
--
-- Like hybrid_search_timing.sql (read that first), but for the demo collection and as an
-- anonymous session: the `authenticated` role with `is_anonymous` true, so RLS is paid for.
-- It only reads, inside a transaction that is rolled back. Run it three times.
begin;

select set_config('request.jwt.claims',
  json_build_object('sub', '00000000-0000-0000-0000-000000000000', 'role', 'authenticated',
                    'is_anonymous', true)::text, true);

set local role authenticated;

explain (analyze, buffers, summary on)
select count(*)
  from (
    select c.embedding as e, split_part(c.text, ' ', 5) as word
      from public.chunks c join public.papers p on p.id = c.paper_id
     where p.collection_id = '00000000-0000-0000-0000-0000000000de'
       and c.embedding is not null and not c.is_reference and p.status = 'ready'
     order by c.paper_id, c.ordinal
     limit 1
  ) q,
  lateral public.hybrid_search(q.word, q.e, '00000000-0000-0000-0000-0000000000de', 10, 20, 60);

rollback;
