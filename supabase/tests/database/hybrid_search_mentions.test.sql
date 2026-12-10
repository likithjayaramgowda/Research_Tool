-- @-mentions in hybrid_search (slice 2.8, D37): only_papers and per_paper.
--
-- The set-up is made so that one paper crowds out the others. Paper A has six chunks that are
-- both closer in meaning and richer in the word "alpha" than anything in paper B or C, so in
-- either search, A fills every place first. With `candidates` at 4, B can only be found if the
-- filter works INSIDE both searches, and only keeps its places if each paper has a quota.
--
-- As in hybrid_search.test.sql, a chunk "at angle t" is (cos t, sin t, 0, ...), so a smaller
-- angle is a closer meaning. Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(18);

insert into auth.users (id, is_anonymous) values
  ('e0000000-0000-0000-0000-000000000001', false),
  ('e0000000-0000-0000-0000-000000000002', false);
insert into public.collections (id, owner_id, name) values
  ('ec000000-0000-0000-0000-000000000001', 'e0000000-0000-0000-0000-000000000001', 'One'),
  ('ec000000-0000-0000-0000-000000000002', 'e0000000-0000-0000-0000-000000000002', 'Two');
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status) values
  ('e1000000-0000-0000-0000-00000000000a', 'ec000000-0000-0000-0000-000000000001', 'e/a.pdf', 'a.pdf', 1, 'ready'),
  ('e1000000-0000-0000-0000-00000000000b', 'ec000000-0000-0000-0000-000000000001', 'e/b.pdf', 'b.pdf', 1, 'ready'),
  ('e1000000-0000-0000-0000-00000000000c', 'ec000000-0000-0000-0000-000000000001', 'e/c.pdf', 'c.pdf', 1, 'ready'),
  ('e1000000-0000-0000-0000-00000000000d', 'ec000000-0000-0000-0000-000000000002', 'e/d.pdf', 'd.pdf', 1, 'ready');

create function pg_temp.vec(theta float8) returns extensions.vector language sql as $$
  select (array[cos(theta), sin(theta)]::float8[] || array_fill(0::float8, array[382]))::extensions.vector
$$;

-- A chunk's id ends in its paper's letter and its number: ...a1 is A's first.
insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version, embedding, embedding_model)
select ('e2000000-0000-0000-0000-0000000000' || paper || n)::uuid,
       ('e1000000-0000-0000-0000-00000000000' || paper)::uuid,
       n, 1, 1, body, 'test', pg_temp.vec(angle + n * 0.01), 'test'
from (values ('a', 0.1::float8, 'alpha alpha alpha alpha', 6),
             ('b', 0.8::float8, 'alpha beta', 4),
             ('c', 1.2::float8, 'alpha gamma', 2),
             ('d', 0.0::float8, 'alpha alpha alpha alpha alpha', 2)) as p(paper, angle, body, size),
     generate_series(1, size) as n;

create function pg_temp.sign_in(uid text) returns void language sql as $$
  select set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', false)::text, true);
$$;

create function pg_temp.paper(letter text) returns uuid language sql as $$
  select ('e1000000-0000-0000-0000-00000000000' || letter)::uuid
$$;

-- What was found, as "how many from each paper": a4,b2.
create function pg_temp.shares(named uuid[], per int default null, n int default 10, cand int default 20,
                               q text default 'alpha',
                               collection uuid default 'ec000000-0000-0000-0000-000000000001')
returns text language sql as $$
  select coalesce(string_agg(letter || total, ',' order by letter), '')
    from (select right(paper_id::text, 1) as letter, count(*) as total
            from public.hybrid_search(q, pg_temp.vec(0.0), collection, n, cand, 60, named, per)
           where paper_id::text like 'e1000000-%'
           group by 1) s
$$;

set local role authenticated;
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000001');

-- ── without mentions, as before ────────────────────────────────────────────────────────────
select is(pg_temp.shares(null, null, 6, 6), 'a6',
  'no mentions: paper A takes every place');
select is(pg_temp.shares(null, 1, 6, 6), 'a6',
  'per_paper is ignored when no papers are named');

-- ── the filter is inside both searches ─────────────────────────────────────────────────────
select is(pg_temp.shares(array[pg_temp.paper('b')], null, 10, 4), 'b4',
  'one paper: its chunks are found although A fills the top 4 of both unfiltered searches');
select is(
  (select format('%s keyword, %s meaning', count(keyword_rank), count(meaning_rank))
     from public.hybrid_search('alpha', pg_temp.vec(0.0), 'ec000000-0000-0000-0000-000000000001',
                               10, 4, 60, array[pg_temp.paper('b')])),
  '4 keyword, 4 meaning', '...and both searches found them');
select is(pg_temp.shares(array[pg_temp.paper('b')], null, 10, 4, 'nonexistentword'), 'b4',
  'the meaning search filters on its own');
select is(
  (select count(*)::int from public.hybrid_search('alpha', pg_temp.vec(0.0),
     'ec000000-0000-0000-0000-000000000001', 20, 20, 60, array[pg_temp.paper('c')])
    where paper_id <> pg_temp.paper('c')),
  0, 'nothing from a paper that was not named, from either search');
select is(pg_temp.shares(array[pg_temp.paper('b')], 1, 10), 'b4',
  'one paper gets every place: per_paper does not limit it');

-- ── each named paper keeps its places ──────────────────────────────────────────────────────
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('b')], 3, 6), 'a3,b3',
  'two papers: three places each, although A outranks B everywhere');
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('b'), pg_temp.paper('c')], 2, 10),
  'a2,b2,c2', 'three papers: two each');
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('c')], 4, 8), 'a4,c2',
  'a paper with fewer chunks than its places gives what it has');
select is(
  (select string_agg(right(chunk_id::text, 2), ',' order by rrf_score desc)
     -- By meaning alone: every chunk of a paper has the same words, so keyword ranks tie and
     -- their order is arbitrary.
     from public.hybrid_search('nonexistentword', pg_temp.vec(0.0),
                               'ec000000-0000-0000-0000-000000000001',
                               10, 20, 60, array[pg_temp.paper('a'), pg_temp.paper('b')], 2)),
  'a1,a2,b1,b2', 'the places go to each paper''s best, in score order');

-- ── no per_paper with two or more papers: the even split (it used to return nothing) ────────
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('b')], null, 6), 'a3,b3',
  'two papers and no per_paper: the six places split three and three');
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('b'), pg_temp.paper('c')], null, 7),
  'a2,b2,c2', '...seven places for three papers is two each: the division rounds down');
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('b'), pg_temp.paper('c')], null, 2),
  'a1,b1', '...fewer places than papers: one each, as far as the places go');
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('b')], 1, 6), 'a1,b1',
  'a per_paper that is given still wins over the split');

-- ── the filter only narrows ────────────────────────────────────────────────────────────────
select is(pg_temp.shares(array[pg_temp.paper('d')]), '',
  'another student''s paper is not found in my collection');
select is(pg_temp.shares(array[pg_temp.paper('d')], null, 10, 20, 'alpha',
                         'ec000000-0000-0000-0000-000000000002'), '',
  '...nor with their collection id as well (RLS, security invoker)');
select is(pg_temp.shares(array[pg_temp.paper('a'), pg_temp.paper('d')], 5), 'a5',
  'naming it beside my own adds nothing of theirs');

select * from finish();
rollback;
