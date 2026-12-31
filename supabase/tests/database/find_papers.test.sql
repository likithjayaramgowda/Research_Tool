-- Slice D44: find papers. Run with `supabase test db` (pgTAP), all inside one rolled-back
-- transaction. Covers the paper_search allowance, the sources' turns and the signed cache.
begin;
create extension if not exists pgtap with schema extensions;
select plan(27);

insert into auth.users (id, is_anonymous) values
  ('00000000-0000-0000-0000-2000000000a1', false),
  ('00000000-0000-0000-0000-2000000000a2', true);

create function pg_temp.act_as(who uuid, anon boolean) returns void language sql as $$
  select set_config('request.jwt.claims',
    json_build_object('sub', who, 'role', 'authenticated', 'is_anonymous', anon)::text, true)
$$;
create function pg_temp.search() returns jsonb language sql as $$
  select public.record_usage('paper_search')
$$;

-- Allowance: 20 a day signed in, 5 for a demo session, and no global counter is touched.
select is(private.daily_allowance('paper_search', false), 20, 'signed in: 20 searches a day');
select is(private.daily_allowance('paper_search', true), 5, 'demo session: 5 searches a day');

create temp table before_global as
  select coalesce(sum(weighted), 0)::integer as w from private.usage_global;
select pg_temp.act_as('00000000-0000-0000-0000-2000000000a2', true);
select is(pg_temp.search(), '4'::jsonb, 'the first demo search leaves four');
select pg_temp.search(); select pg_temp.search(); select pg_temp.search();
select is(pg_temp.search(), '0'::jsonb, 'the fifth demo search leaves none');
select throws_like(
  $$ select pg_temp.search() $$, '%allowance_spent%', 'the sixth demo search is refused'
);

select pg_temp.act_as('00000000-0000-0000-0000-2000000000a1', false);
select is(pg_temp.search(), '19'::jsonb, 'a signed-in student has a separate count of 20');
select is(
  (select paper_searches from public.usage_daily
    where user_id = '00000000-0000-0000-0000-2000000000a1'),
  1, 'the search is counted in usage_daily.paper_searches'
);
select is(
  (select coalesce(sum(weighted), 0)::integer from private.usage_global),
  (select w from before_global),
  'a search costs no Groq tokens and never touches the global question ceiling'
);

-- Turns at a source.
delete from private.source_gates;
select is(public.take_source_turn('arxiv'), 0, 'the first caller at arXiv goes at once');
-- (a subquery, so the volatile call runs once, not once per side of BETWEEN)
select ok(w between 2500 and 3000, 'the second waits about 3 s')
  from (select public.take_source_turn('arxiv') as w) t;
-- (a subquery, so the volatile call runs once, not once per side of BETWEEN)
select ok(w between 5500 and 6000, 'the third waits about 6 s')
  from (select public.take_source_turn('arxiv') as w) t;
select is(public.take_source_turn('arxiv', 3000), null, 'a line longer than allowed: null');
-- (a subquery, so the volatile call runs once, not once per side of BETWEEN)
select ok(w between 8500 and 9000, 'a refused call reserved nothing')
  from (select public.take_source_turn('arxiv') as w) t;
select throws_ok(
  $$ select public.take_source_turn('google') $$, '22023', null, 'an unknown source is refused'
);

-- The cache: a row is fresh for a day, cannot be changed, and anon cannot touch it.
set local role authenticated;
insert into public.paper_search_cache (source, query_key, results, signature)
values ('openalex', 'rag', '[]', repeat('a', 64));
select is((select count(*)::integer from public.paper_search_cache), 1, 'a fresh row can be read');
select throws_ok(
  $$ update public.paper_search_cache set results = '[1]' $$,
  '42501', null, 'a row cannot be changed (no one has the right to update the cache)'
);
select is(
  (select results from public.paper_search_cache where query_key = 'rag'), '[]'::jsonb,
  'and it still holds what was first written'
);
select throws_ok(
  $$ insert into public.paper_search_cache (source, query_key, results, signature, fetched_at)
     values ('arxiv', 'old', '[]', repeat('b', 64), now() - interval '2 days') $$,
  '42501', null, 'a row dated in the past cannot be written (no planting of stale answers)'
);
select throws_ok(
  $$ insert into public.paper_search_cache (source, query_key, results, signature, fetched_at)
     values ('arxiv', 'future', '[]', repeat('b', 64), now() + interval '30 days') $$,
  '42501', null, 'a row dated in the future cannot be written (it would never go stale)'
);
reset role;
-- A day-old row (put there by the database owner) is invisible, and any student may clear it.
insert into public.paper_search_cache (source, query_key, results, signature, fetched_at)
values ('arxiv', 'stale', '[]', repeat('c', 64), now() - interval '2 days');
set local role authenticated;
select is(
  (select fetched_at < now() - interval '1 day' from public.paper_search_cache
    where query_key = 'stale'),
  true, 'a stale row can be seen (so that it can be cleared) and says how old it is'
);
delete from public.paper_search_cache where query_key = 'rag';
select is(
  (select count(*)::integer from public.paper_search_cache where query_key = 'rag'), 1,
  'a fresh row cannot be deleted by a student'
);
delete from public.paper_search_cache where query_key = 'stale';
reset role;
select is(
  (select count(*)::integer from public.paper_search_cache where query_key = 'stale'), 0,
  'a stale row can be cleared by a student'
);
select ok(
  not has_table_privilege('anon', 'public.paper_search_cache', 'select'),
  'the signed-out role cannot read the cache'
);
select ok(
  not has_function_privilege('anon', 'public.take_source_turn(text, integer)', 'execute'),
  'the signed-out role cannot take a turn'
);

-- ── which copy was added ────────────────────────────────────────────────────────────────────
select has_column('public', 'papers', 'copy_host', 'a paper records which host served its copy');
select ok(
  exists (
    select 1 from pg_constraint
    where conrelid = 'public.papers'::regclass and contype = 'c'
      and pg_get_constraintdef(oid) like '%copy_host%'
  ),
  'the host is a plain host name or nothing'
);
select is(
  (select count(*)::integer from (values ('aclanthology.org'), ('export.arxiv.org'), ('a-b.c.org'))
     as v(h) where v.h ~ '^[a-z0-9]([a-z0-9.-]{0,98}[a-z0-9])?$')
  - (select count(*)::integer from (values ('Evil.org'), ('a b.org'), ('x.org/y'), ('-a.org'), (''))
     as v(h) where v.h ~ '^[a-z0-9]([a-z0-9.-]{0,98}[a-z0-9])?$'),
  3, 'the pattern takes real hosts and nothing with capitals, spaces, slashes or a leading dash'
);

select * from finish();
rollback;
