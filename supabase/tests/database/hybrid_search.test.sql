-- hybrid_search (slice 2.1, D34), exercised inside the database with pgTAP.
--
-- Chunks are given hand-made vectors: the query is the unit vector along the first axis, and a
-- chunk "at angle t" is (cos t, sin t, 0, ...), so a smaller angle is a closer meaning and the
-- meaning ranking is exactly the order of the angles. Keyword rank comes from how many times the
-- word "alpha" appears in a chunk's text (ts_rank_cd rewards more occurrences).
--
-- The worked example from D34: keyword finds C7, C2, C9; meaning finds C2, C5, C7. Fused by
-- position (k = 60), the answer is C2, C7, C5: C2 and C7 are in BOTH lists, C5 in one.
--
-- Everything is rolled back. The searches run as the `authenticated` role with a JWT, so RLS
-- (security invoker) is really in force.
begin;
create extension if not exists pgtap with schema extensions;
select plan(18);

insert into auth.users (id, is_anonymous) values
  ('f0000000-0000-0000-0000-000000000001', false),
  ('f0000000-0000-0000-0000-000000000002', false);
insert into public.collections (id, owner_id, name) values
  ('fc000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000001', 'One'),
  ('fc000000-0000-0000-0000-000000000002', 'f0000000-0000-0000-0000-000000000002', 'Two');

-- One paper per case. Only the first (and the other student's and the demo's) is ready.
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status) values
  ('f1000000-0000-0000-0000-000000000001', 'fc000000-0000-0000-0000-000000000001', 'f/1.pdf', '1.pdf', 1, 'ready'),
  ('f1000000-0000-0000-0000-000000000002', 'fc000000-0000-0000-0000-000000000001', 'f/2.pdf', '2.pdf', 1, 'reading'),
  ('f1000000-0000-0000-0000-000000000003', 'fc000000-0000-0000-0000-000000000002', 'f/3.pdf', '3.pdf', 1, 'ready'),
  ('f1000000-0000-0000-0000-0000000000dd', '00000000-0000-0000-0000-0000000000de', 'demo/hs.pdf', 'd.pdf', 1, 'ready');

create function pg_temp.vec(theta float8) returns extensions.vector language sql as $$
  select (array[cos(theta), sin(theta)]::float8[] || array_fill(0::float8, array[382]))::extensions.vector
$$;

-- The last two characters of a chunk id are its name: 02 is "C2".
insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version,
                           is_reference, embedding, embedding_model) values
  -- the library's real chunks
  ('f2000000-0000-0000-0000-000000000002', 'f1000000-0000-0000-0000-000000000001', 0, 1, 1, 'alpha alpha beta', 'test', false, pg_temp.vec(0.1), 'test'),
  ('f2000000-0000-0000-0000-000000000005', 'f1000000-0000-0000-0000-000000000001', 1, 1, 1, 'gamma delta', 'test', false, pg_temp.vec(0.2), 'test'),
  ('f2000000-0000-0000-0000-000000000007', 'f1000000-0000-0000-0000-000000000001', 2, 1, 1, 'alpha alpha alpha beta', 'test', false, pg_temp.vec(0.3), 'test'),
  ('f2000000-0000-0000-0000-000000000009', 'f1000000-0000-0000-0000-000000000001', 3, 1, 1, 'alpha gamma', 'test', false, pg_temp.vec(1.2), 'test'),
  ('f2000000-0000-0000-0000-000000000001', 'f1000000-0000-0000-0000-000000000001', 4, 1, 1, 'epsilon zeta', 'test', false, pg_temp.vec(1.4), 'test'),
  -- would top both lists if it were not excluded: a References chunk, closest and most "alpha"
  ('f2000000-0000-0000-0000-0000000000a1', 'f1000000-0000-0000-0000-000000000001', 5, 1, 1, 'alpha alpha alpha alpha alpha', 'test', true, pg_temp.vec(0.0), 'test'),
  -- a chunk of a paper still being processed
  ('f2000000-0000-0000-0000-0000000000a2', 'f1000000-0000-0000-0000-000000000002', 0, 1, 1, 'alpha alpha alpha alpha alpha', 'test', false, pg_temp.vec(0.0), 'test'),
  -- another student's chunk, also a perfect match
  ('f2000000-0000-0000-0000-0000000000a3', 'f1000000-0000-0000-0000-000000000003', 0, 1, 1, 'alpha alpha alpha alpha alpha', 'test', false, pg_temp.vec(0.0), 'test'),
  -- the demo's chunk
  ('f2000000-0000-0000-0000-0000000000a4', 'f1000000-0000-0000-0000-0000000000dd', 0, 1, 1, 'alpha alpha alpha alpha alpha', 'test', false, pg_temp.vec(0.0), 'test');
-- a chunk the embed step has not reached: findable by keyword only, and it must not be found
insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version) values
  ('f2000000-0000-0000-0000-0000000000a5', 'f1000000-0000-0000-0000-000000000001', 6, 1, 1, 'alpha alpha alpha alpha alpha', 'test');

create function pg_temp.sign_in(uid text, anonymous boolean) returns void language sql as $$
  select set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true);
$$;

-- The names of the chunks found, best first.
create function pg_temp.found(q text, collection uuid, n int default 10, cand int default 20)
returns text language sql as $$
  select coalesce(string_agg(right(chunk_id::text, 2), ',' order by rrf_score desc, chunk_id), '')
    from public.hybrid_search(q, pg_temp.vec(0.0), collection, n, cand)
   -- only this file's chunks: the seed's own (…0a, …0b, …0d) are also embedded
   where chunk_id::text like 'f2000000-%'
$$;

set local role authenticated;
select pg_temp.sign_in('f0000000-0000-0000-0000-000000000001', false);

-- ── the worked example ─────────────────────────────────────────────────────────────────────
-- With 3 candidates from each search: keyword = C7, C2, C9 and meaning = C2, C5, C7.
select is(pg_temp.found('alpha', 'fc000000-0000-0000-0000-000000000001', 3, 3), '02,07,05',
  'D34 worked example: C2 and C7 (in both lists) beat C5 (one list); C9 is cut by match_count');
select is(pg_temp.found('alpha', 'fc000000-0000-0000-0000-000000000001', 10, 3), '02,07,05,09',
  'with room for every result: C2, C7, C5, C9');

select is(
  (select string_agg(format('%s:%s/%s', right(chunk_id::text, 2), coalesce(keyword_rank::text, '-'),
                            coalesce(meaning_rank::text, '-')), ' ' order by rrf_score desc)
     from public.hybrid_search('alpha', pg_temp.vec(0.0), 'fc000000-0000-0000-0000-000000000001', 10, 3)),
  '02:2/1 07:1/3 05:-/2 09:3/-',
  'each result says where each search put it, and null where a search did not find it');

select ok(
  (select abs(rrf_score - (1.0/62 + 1.0/61)) < 1e-12
     from public.hybrid_search('alpha', pg_temp.vec(0.0), 'fc000000-0000-0000-0000-000000000001', 10, 3)
    where right(chunk_id::text, 2) = '02'),
  'the score is 1/(60+position) per list, summed: C2 is 2nd for keyword and 1st for meaning');

select ok(
  (select abs(rrf_score - 1.0/62) < 1e-12
     from public.hybrid_search('alpha', pg_temp.vec(0.0), 'fc000000-0000-0000-0000-000000000001', 10, 3)
    where right(chunk_id::text, 2) = '05'),
  'a chunk found by only one search scores only that list''s share');

select ok(
  (select abs(meaning_similarity - cos(0.2)) < 1e-6
     from public.hybrid_search('alpha', pg_temp.vec(0.0), 'fc000000-0000-0000-0000-000000000001', 10, 3)
    where right(chunk_id::text, 2) = '05'),
  'meaning_similarity is 1 minus the cosine distance');

select is(
  (select count(*)::int from public.hybrid_search('alpha', pg_temp.vec(0.0), 'fc000000-0000-0000-0000-000000000001', 2, 3)),
  2, 'match_count limits how many come back');

-- ── an empty keyword match still returns the meaning results ───────────────────────────────
select is(pg_temp.found('nonexistentword', 'fc000000-0000-0000-0000-000000000001', 3, 3), '02,05,07',
  'no keyword match: the meaning results still come back, in meaning order');
select is(
  (select count(*)::int from public.hybrid_search('nonexistentword', pg_temp.vec(0.0), 'fc000000-0000-0000-0000-000000000001', 3, 3)
    where keyword_rank is not null),
  0, '...and none of them claims a keyword rank');
select is(pg_temp.found('', 'fc000000-0000-0000-0000-000000000001', 3, 3), '02,05,07',
  'an empty question text behaves the same way');

-- ── what is never searched ─────────────────────────────────────────────────────────────────
-- With the default 20 candidates every eligible chunk is in the meaning list, so the result is
-- exactly the five real chunks: not the References chunk (a1), the paper still reading (a2),
-- the chunk with no embedding (a5), another student's (a3) or the demo's (a4).
select is(pg_temp.found('alpha', 'fc000000-0000-0000-0000-000000000001'), '02,07,09,05,01',
  'only ready, embedded, non-reference chunks of the one collection are searched');

select is(pg_temp.found('alpha', 'fc000000-0000-0000-0000-000000000002'), '',
  'another student''s collection id returns nothing (RLS, security invoker)');

select is(pg_temp.found('alpha', '00000000-0000-0000-0000-0000000000de'), 'a4',
  'the demo is searched when, and only when, its id is passed');

-- The same user id on an ANONYMOUS token owns nothing: only the demo is open to it.
select pg_temp.sign_in('f0000000-0000-0000-0000-000000000001', true);
select is(pg_temp.found('alpha', 'fc000000-0000-0000-0000-000000000001'), '',
  'an anonymous session finds nothing in a library, even one its user id owns');
select is(pg_temp.found('alpha', '00000000-0000-0000-0000-0000000000de'), 'a4',
  '...and can search the demo');

reset role;
-- ── the guard in D22 ───────────────────────────────────────────────────────────────────────
select is(
  (select array_agg(p.proname::text order by p.proname)
     from pg_proc p where p.pronamespace = 'public'::regnamespace and p.prosecdef),
  array['handle_new_user', 'record_usage'],
  'hybrid_search did not add a security definer function'
);
select is(
  (select format('definer=%s volatility=%s', prosecdef, provolatile)
     from pg_proc where proname = 'hybrid_search' and pronamespace = 'public'::regnamespace),
  'definer=f volatility=s',
  'hybrid_search is security invoker and stable'
);
select ok(
  not has_function_privilege('anon', 'public.hybrid_search(text, extensions.vector, uuid, int, int, int, uuid[], int)', 'execute')
  and has_function_privilege('authenticated', 'public.hybrid_search(text, extensions.vector, uuid, int, int, int, uuid[], int)', 'execute'),
  'the bare anon key cannot call it; any session can'
);

select * from finish();
rollback;
