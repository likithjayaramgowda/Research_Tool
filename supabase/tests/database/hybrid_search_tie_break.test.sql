-- hybrid_search breaks every tie by chunk id (2026-12-22), so equal matches come back in the same
-- order every time. Rows are inserted in a SHUFFLED order (by a hash of the id), and each scenario
-- has 8 to 12 tied rows, so a missing tie-break cannot pass by luck: Postgres returns tied rows in
-- whatever order it happens to find them, and that is not the id order. Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(13);

insert into auth.users (id, is_anonymous) values ('f0000000-0000-0000-0000-000000000001', false);

-- A 384-number vector from its first two numbers. e1 = (1, 0) is the question's vector;
-- e2 = (0.6, 0.8) is less close to it.
create function pg_temp.vec(a float8, b float8) returns extensions.vector language sql as $$
  select (array[a, b] || array_fill(0::float8, array[382]))::extensions.vector
$$;

-- Five collections, one scenario each (n = 1..5). Collection n has paper a (and, in 4 and 5, b).
insert into public.collections (id, owner_id, name)
select ('fc00000' || n || '-0000-0000-0000-000000000001')::uuid, 'f0000000-0000-0000-0000-000000000001', 'C' || n
from generate_series(1, 5) n;
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status)
select ('f100000' || n || '-0000-0000-0000-00000000000' || p)::uuid,
       ('fc00000' || n || '-0000-0000-0000-000000000001')::uuid, 'f/' || n || p || '.pdf', n || p || '.pdf', 1, 'ready'
from generate_series(1, 5) n, (values ('a'), ('b')) as q(p)
where n in (4, 5) or p = 'a';

-- put(collection, paper letter, chunk numbers, text, vector): one chunk per number, inserted in
-- shuffled order. The chunk's id ends in its number (two digits); its ordinal is 100 minus the
-- number, because the search reads a paper's chunks through the (paper, ordinal) index: the natural
-- order of tied rows is then the REVERSE of the id order.
create function pg_temp.put(n int, p text, numbers int[], body text, v extensions.vector) returns void
language sql as $$
  insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version, embedding, embedding_model)
  select ('f200000' || n || '-0000-0000-0000-0000000000' || lpad(k::text, 2, '0'))::uuid,
         ('f100000' || n || '-0000-0000-0000-00000000000' || p)::uuid, 100 - k, 1, 1, body, 'test', v, 'test'
    from unnest(numbers) k order by md5(k::text || n::text)
$$;

-- 1. Everything ties: twelve chunks with the same words and the same vector.
select pg_temp.put(1, 'a', array(select generate_series(1, 12)), 'zebra', pg_temp.vec(1, 0));
-- 2. Only the meaning ties: the same vector, and no word in common with the question.
select pg_temp.put(2, 'a', array(select generate_series(1, 12)), 'apples', pg_temp.vec(1, 0));
-- 3. Only the keywords tie: the same words, twelve different vectors (their order is not the id order).
insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version, embedding, embedding_model)
select ('f2000003-0000-0000-0000-0000000000' || lpad(k::text, 2, '0'))::uuid,
       'f1000003-0000-0000-0000-00000000000a', 100 - k, 1, 1, 'zebra', 'test',
       pg_temp.vec(cos(((k * 5) % 12) * 0.05), sin(((k * 5) % 12) * 0.05)), 'test'
  from generate_series(1, 12) k order by md5(k::text || '3');
-- 4 and 5. Eight pairs whose fused scores tie exactly. X ('zebra apples', further from the
--    question's vector) is 1st by keyword and 2nd by meaning; Y ('zebra', the same vector) the
--    reverse; the i-th X ties with the i-th Y (1/(60+i) + 1/(60+8+i) either way). Ids are chosen
--    so that in half the pairs X has the lower id and in half Y does, and every pair's ids are
--    lower than the next pair's: so the id order is also the expected result order.
--    X: 10 21 30 41 50 61 70 81     Y: 05 22 25 42 45 62 65 82
-- 4. All sixteen in paper a, and a seventeenth chunk (90) alone in paper b.
select pg_temp.put(4, 'a', array[10, 21, 30, 41, 50, 61, 70, 81], 'zebra apples', pg_temp.vec(0.6, 0.8));
select pg_temp.put(4, 'a', array[5, 22, 25, 42, 45, 62, 65, 82], 'zebra', pg_temp.vec(1, 0));
select pg_temp.put(4, 'b', array[90], 'unrelated', pg_temp.vec(0, 1));
-- 5. The same pairs, but all the X chunks are in paper b and all the Y chunks in paper a.
select pg_temp.put(5, 'b', array[10, 21, 30, 41, 50, 61, 70, 81], 'zebra apples', pg_temp.vec(0.6, 0.8));
select pg_temp.put(5, 'a', array[5, 22, 25, 42, 45, 62, 65, 82], 'zebra', pg_temp.vec(1, 0));

set local role authenticated;
select set_config('request.jwt.claims',
  json_build_object('sub', 'f0000000-0000-0000-0000-000000000001', 'role', 'authenticated',
                    'is_anonymous', false)::text, true);

-- What came back, in the order it came back (no ORDER BY of ours: the function's own order is what
-- is tested). By default "id:keyword rank:meaning rank" with the last two characters of the id;
-- with ids_only, just the ids.
create function pg_temp.got(q text, n int, only_papers uuid[] default null, per_paper int default null,
                            candidates int default 20, places int default 10, ids_only boolean default false)
returns text language sql as $$
  select string_agg(case when ids_only then right(chunk_id::text, 2)
                         else right(chunk_id::text, 2) || ':' || coalesce(keyword_rank::text, '-') || ':'
                              || coalesce(meaning_rank::text, '-') end, ',' order by ord)
    from public.hybrid_search(q, pg_temp.vec(1, 0), ('fc00000' || n || '-0000-0000-0000-000000000001')::uuid,
                              places, candidates, 60, only_papers, per_paper)
         with ordinality as h(chunk_id, paper_id, keyword_rank, meaning_rank, meaning_similarity, rrf_score, ord)
$$;

-- 1. Everything ties: both lists and the result follow the chunk ids.
select is(pg_temp.got('zebra', 1, null, null, 20, 12),
  '01:1:1,02:2:2,03:3:3,04:4:4,05:5:5,06:6:6,07:7:7,08:8:8,09:9:9,10:10:10,11:11:11,12:12:12',
  'twelve identical chunks: both ranks, and the result, follow the chunk ids');
select is((select count(distinct pg_temp.got('zebra', 1, null, null, 20, 12)) from generate_series(1, 5)), 1::bigint,
  'five calls in a row give one answer');
select is(pg_temp.got('zebra', 1, null, null, 3), '01:1:1,02:2:2,03:3:3',
  'both searches keep the three lowest ids when only three places are left (candidates = 3)');
select is(pg_temp.got('zebra', 1, null, null, 20, 5, true), '01,02,03,04,05',
  'five places: the five lowest ids (the result is cut by score, then id)');
-- 2. Only the meaning ties.
select is(pg_temp.got('zebra', 2, null, null, 20, 12, true), '01,02,03,04,05,06,07,08,09,10,11,12',
  'tied meaning: identical vectors come back by chunk id');
select is(pg_temp.got('zebra', 2, null, null, 3), '01:-:1,02:-:2,03:-:3',
  'tied meaning, cut at three candidates: the three lowest ids survive');
-- 3. Only the keywords tie; the meaning ranks (not in id order) differ.
select is((select string_agg(right(chunk_id::text, 2) || ':' || keyword_rank, ',' order by chunk_id)
             from public.hybrid_search('zebra', pg_temp.vec(1, 0), 'fc000003-0000-0000-0000-000000000001', 12, 20, 60)),
  '01:1,02:2,03:3,04:4,05:5,06:6,07:7,08:8,09:9,10:10,11:11,12:12',
  'tied keywords: equal matches rank by chunk id, whatever their meaning ranks are');
-- 4. Pairs whose fused scores tie exactly, in one paper.
select is((select count(distinct rrf_score) from public.hybrid_search('zebra apples', pg_temp.vec(1, 0),
    'fc000004-0000-0000-0000-000000000001', 20, 20, 60) where paper_id = 'f1000004-0000-0000-0000-00000000000a'),
  8::bigint, 'sixteen chunks in paper a make eight exactly equal pairs of fused scores');
select is(pg_temp.got('zebra apples', 4, array['f1000004-0000-0000-0000-00000000000a']::uuid[], null, 20, 20, true),
  '05,10,21,22,25,30,41,42,45,50,61,62,65,70,81,82', 'tied pairs: each pair is in chunk id order');
select is(pg_temp.got('zebra apples', 4, array['f1000004-0000-0000-0000-00000000000a']::uuid[], null, 20, 3, true),
  '05,10,21', 'three places: the tie at the cut goes to the lower id');
select is((select string_agg(right(chunk_id::text, 2), ',' order by chunk_id) from public.hybrid_search('zebra apples',
    pg_temp.vec(1, 0), 'fc000004-0000-0000-0000-000000000001', 20, 20, 60,
    array['f1000004-0000-0000-0000-00000000000a', 'f1000004-0000-0000-0000-00000000000b']::uuid[], 3)),
  '05,10,21,90', 'three places per paper: paper a keeps the three lowest ids of its tied pairs');
-- 5. The same pairs across two papers: broken by chunk id, not by paper.
select is((select count(distinct rrf_score) from public.hybrid_search('zebra apples', pg_temp.vec(1, 0),
    'fc000005-0000-0000-0000-000000000001', 20, 20, 60)), 8::bigint,
  'across two papers there are still eight exactly equal pairs');
select is(pg_temp.got('zebra apples', 5, null, null, 20, 20, true),
  '05,10,21,22,25,30,41,42,45,50,61,62,65,70,81,82', 'a tie between papers goes to the lower chunk id');

select * from finish();
rollback;
