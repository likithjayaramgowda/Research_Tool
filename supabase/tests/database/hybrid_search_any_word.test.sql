-- The keyword half of hybrid_search matches ANY word of the question (2026-12-15), and still ranks
-- the passages with more of the words first. Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(8);

insert into auth.users (id, is_anonymous) values ('f0000000-0000-0000-0000-000000000001', false);
insert into public.collections (id, owner_id, name) values
  ('fc000000-0000-0000-0000-000000000001', 'f0000000-0000-0000-0000-000000000001', 'One');
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status) values
  ('f1000000-0000-0000-0000-00000000000a', 'fc000000-0000-0000-0000-000000000001', 'f/a.pdf', 'a.pdf', 1, 'ready');

-- Every chunk has the same meaning, so only the keyword list can tell them apart.
insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version, embedding, embedding_model)
select ('f2000000-0000-0000-0000-00000000000' || n)::uuid,
       'f1000000-0000-0000-0000-00000000000a', n, 1, 1, body, 'test',
       (array[1.0::float8] || array_fill(0::float8, array[383]))::extensions.vector, 'test'
from (values (1, 'zebra apples'), (2, 'zebra'), (3, 'apples oranges'), (4, 'unrelated words')) as c(n, body);

set local role authenticated;
select set_config('request.jwt.claims',
  json_build_object('sub', 'f0000000-0000-0000-0000-000000000001', 'role', 'authenticated',
                    'is_anonymous', false)::text, true);

-- Which chunks (by number) the keyword list found, best first.
create function pg_temp.found(q text) returns text language sql as $$
  select coalesce(string_agg(right(chunk_id::text, 1), ',' order by keyword_rank), '')
    from public.hybrid_search(q,
           (array[1.0::float8] || array_fill(0::float8, array[383]))::extensions.vector,
           'fc000000-0000-0000-0000-000000000001', 10, 20, 60)
   where keyword_rank is not null
$$;

select is((select string_agg(c, ',' order by c) from unnest(string_to_array(pg_temp.found('zebra oranges'), ',')) c),
  '1,2,3', 'no passage has both words, yet each passage with either one is found');
select is(pg_temp.found('zebra'), '1,2', 'one word still works');
select is(left(pg_temp.found('zebra apples'), 1), '1',
  'the passage with both words ranks first');
select is(pg_temp.found('zebra apples oranges'), '1,3,2',
  'more matching words rank higher (1: two words, 3: two, 2: one)');
select is(pg_temp.found('apple'), '1,3', 'words are matched by stem ("apple" finds "apples")');
select is(pg_temp.found('the of and'), '', 'only stop words: nothing from the keyword list, no error');
select is(pg_temp.found('"zebra" -apples'), '1,2,3',
  'quotes and a minus are no longer operators: they are ignored');
select is(pg_temp.found('nonexistentword'), '', 'a word in no passage finds nothing');

select * from finish();
rollback;
