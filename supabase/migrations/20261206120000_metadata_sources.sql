-- Where each piece of a paper's reference metadata came from (D20).
--
-- ADDITIVE (D32): one new column with a default. The code deployed before this ignores it, and
-- the worker deployed before this never writes it, so either may go first.
--
-- {"title": "pdf", "authors": "arxiv", "year": "arxiv", "doi": "pdf"}: a key is present only for a
-- value that was found, and the value says which source gave it. Written by the worker (service
-- role). Students may change only `title` (D31), so they cannot touch this column.
alter table public.papers
  add column metadata_sources jsonb not null default '{}'::jsonb
  check (jsonb_typeof(metadata_sources) = 'object');

comment on column public.papers.metadata_sources is
  'Which source gave each metadata field: "pdf" (printed on the paper) or "arxiv" (the arXiv API). '
  'A key exists only for a value that was found (D20).';
