-- Chunker v1: the header column, how it is searched, and replace_chunks with and without one.
-- Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(9);

insert into auth.users (id, is_anonymous) values ('f3000000-0000-0000-0000-000000000001', false);
insert into public.collections (id, owner_id, name)
  values ('f3c00000-0000-0000-0000-000000000001', 'f3000000-0000-0000-0000-000000000001', 'C');
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status)
  values ('f3100000-0000-0000-0000-000000000001', 'f3c00000-0000-0000-0000-000000000001',
          'f/1.pdf', '1.pdf', 1, 'ready');

select col_not_null('public', 'chunks', 'header', 'a chunk always has a header, possibly empty');
select col_default_is('public', 'chunks', 'header', '', 'and it defaults to empty');

-- replace_chunks, as the worker calls it: one chunk with a header, one without the key at all
-- (what code deployed before this migration sends), one with an explicit null.
set local role service_role;
select is(
  public.replace_chunks(
    'f3100000-0000-0000-0000-000000000001',
    jsonb_build_array(
      jsonb_build_object('ordinal', 0, 'section', 'S', 'kind', 'body', 'is_reference', false,
        'page_start', 1, 'page_end', 1, 'text', 'zebra stripes', 'header', 'Ragas — Method',
        'bboxes', '[]'::jsonb, 'embedding', null, 'embedding_model', null, 'chunker_version', 'v1'),
      jsonb_build_object('ordinal', 1, 'section', 'S', 'kind', 'body', 'is_reference', false,
        'page_start', 1, 'page_end', 1, 'text', 'plain text', 'bboxes', '[]'::jsonb,
        'embedding', null, 'embedding_model', null, 'chunker_version', 'v0'),
      jsonb_build_object('ordinal', 2, 'section', 'S', 'kind', 'body', 'is_reference', false,
        'page_start', 1, 'page_end', 1, 'text', 'null header', 'header', null,
        'bboxes', '[]'::jsonb, 'embedding', null, 'embedding_model', null, 'chunker_version', 'v0')
    )
  ), true, 'replace_chunks accepts a header');
reset role;

select is((select header from public.chunks where paper_id = 'f3100000-0000-0000-0000-000000000001' and ordinal = 0), 'Ragas — Method',
          'the header is stored beside the passage');
select is((select text from public.chunks where paper_id = 'f3100000-0000-0000-0000-000000000001' and ordinal = 0), 'zebra stripes',
          'and the passage is untouched');
select is((select array_agg(header order by ordinal) from public.chunks where paper_id = 'f3100000-0000-0000-0000-000000000001' and ordinal in (1, 2)),
          array['', ''], 'a missing or null header is stored as empty');

-- The header is searchable, at the lowest weight.
select ok((select fts @@ plainto_tsquery('english', 'ragas') from public.chunks where paper_id = 'f3100000-0000-0000-0000-000000000001' and ordinal = 0),
          'a word only in the header finds the chunk by keyword');
select is((select fts::text from public.chunks where paper_id = 'f3100000-0000-0000-0000-000000000001' and ordinal = 0),
          $$'method':4 'raga':3 'stripe':2A 'zebra':1A$$,
          'passage words weigh A, header words D (the default weight, which prints as nothing)');
select ok((select ts_rank_cd(fts, plainto_tsquery('english', 'zebra')) >
                  ts_rank_cd(fts, plainto_tsquery('english', 'ragas'))
             from public.chunks where paper_id = 'f3100000-0000-0000-0000-000000000001' and ordinal = 0),
          'a match in the passage outranks the same match in the header');

select * from finish();
rollback;
