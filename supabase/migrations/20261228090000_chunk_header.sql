-- Chunker v1 (D16): each passage gets a header, "paper title — section".
--
-- Why: a passage from the RAGAS paper may never say "RAGAS", so a question that names the paper
-- cannot find it by keyword. The header carries the title and section next to the passage without
-- ever being part of it: `text` stays exactly what the paper says (it is what we quote, check and
-- highlight), and the header lives in its own column.
--
-- The header counts in keyword search at the lowest weight, 'D', so a question's words matching a
-- header never outrank the same words matching the passage ('A'). ts_rank_cd's default weights are
-- D=0.1, C=0.2, B=0.4, A=1.0. (The shortened copy that goes into the EMBEDDED text is made by the
-- worker; it is not stored.)
--
-- Additive (D32): code deployed before this keeps working. Its replace_chunks calls send no
-- header, which is read as '', and an empty header adds nothing to `fts`.

alter table public.chunks
  add column header text not null default '';

comment on column public.chunks.header is
  'Paper title and section, "title — section" (chunker v1). Searched by keyword at a low weight; '
  'a shortened copy is part of what was embedded. Never part of `text`.';

-- Postgres 17 can change a generated column's expression in place. It rewrites the rows and
-- rebuilds the GIN index on `fts`; this table is small, and nothing reads it during a migration.
alter table public.chunks
  alter column fts set expression as (
    setweight(to_tsvector('english'::regconfig, text), 'A')
    || setweight(to_tsvector('english'::regconfig, header), 'D')
  );

comment on column public.chunks.is_reference is
  'Left out of retrieval: the References or Bibliography section (slice 2.1) and, from chunker v1, '
  'end matter: acknowledgements, funding, author contributions, competing interests, data and code '
  'availability, licence text. Kept rather than deleted, so a flag can be undone.';

-- replace_chunks (slice 1.2) now takes `header`. A chunk without one gets ''.
create or replace function public.replace_chunks(paper uuid, new_chunks jsonb)
returns boolean
language plpgsql
volatile
set search_path = ''
as $$
begin
  perform 1 from public.papers p where p.id = paper for update;
  if not found then
    return false;
  end if;
  delete from public.chunks c where c.paper_id = paper;
  insert into public.chunks (
    paper_id, ordinal, section, kind, is_reference, page_start, page_end, text, header, bboxes,
    embedding, embedding_model, chunker_version
  )
  select paper, n.ordinal, n.section, n.kind, n.is_reference, n.page_start, n.page_end, n.text,
         coalesce(n.header, ''), n.bboxes, n.embedding::extensions.vector, n.embedding_model,
         n.chunker_version
    from jsonb_to_recordset(new_chunks) as n (
      ordinal integer, section text, kind text, is_reference boolean, page_start integer,
      page_end integer, text text, header text, bboxes jsonb, embedding text,
      embedding_model text, chunker_version text
    );
  return true;
end;
$$;
