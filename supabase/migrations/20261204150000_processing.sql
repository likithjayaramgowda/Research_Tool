-- Slices 1.2 to 1.4: what the worker needs to process a paper, and live progress (ADR 0015).
--
-- ADDITIVE (D32): a wider status list, two new chunk columns with defaults, new functions only
-- the service role may call, and papers added to Realtime. The code deployed before this keeps
-- working.
--
-- No security definer function (D22). Everything below runs as its caller.


-- ── the stages a paper goes through ─────────────────────────────────────────────────────────
-- uploading -> uploaded -> parsing -> chunking -> embedding -> ready, or failed with a code in
-- papers.error. 'reading' (slice 0.3) is no longer written; it stays so nothing old breaks.
alter table public.papers drop constraint papers_status_check;
alter table public.papers add constraint papers_status_check check (
  status in ('uploading', 'uploaded', 'reading', 'parsing', 'chunking', 'embedding', 'ready', 'failed')
);


-- ── what kind of passage a chunk is ─────────────────────────────────────────────────────────
alter table public.chunks
  add column kind text not null default 'body' check (kind in ('body', 'table', 'caption')),
  add column is_reference boolean not null default false;

comment on column public.chunks.is_reference is
  'Part of the References or Bibliography section: kept, and left out of retrieval (slice 2.1).';
comment on column public.chunks.bboxes is
  '[{"page": 4, "x0": 0.1, "y0": 0.2, "x1": 0.5, "y1": 0.3}, ...] in fractions of the page, origin '
  'top left (litlens_core.document.Box). Slice 2.4 highlights from these.';


-- ── the worker's way to the queue ───────────────────────────────────────────────────────────
-- The pgmq schema is not exposed by the REST API, and the worker holds only the project URL and
-- the service-role key (no database password). These thin functions are that bridge. Only the
-- service role may execute them.
grant usage on schema pgmq to service_role;
grant select, insert, update, delete on pgmq.q_parse_jobs to service_role;

-- Take the next visible job and hide it for `visibility_seconds`. If the worker dies, it simply
-- becomes visible again. read_count includes this read: it is the attempt number.
-- `only_paper` narrows it to one paper's job (local runs and tests).
create function public.parse_jobs_read(visibility_seconds integer, only_paper uuid default null)
returns table (msg_id bigint, read_count integer, paper_id text)
language sql
volatile
set search_path = ''
as $$
  select r.msg_id, r.read_ct, r.message ->> 'paper_id'
    from pgmq.read(
      'parse_jobs', visibility_seconds, 1,
      case when only_paper is null then '{}'::jsonb
           else jsonb_build_object('paper_id', only_paper) end
    ) as r;
$$;

create function public.parse_jobs_done(job bigint)
returns boolean
language sql
volatile
set search_path = ''
as $$
  select pgmq.delete('parse_jobs', job);
$$;

-- Make a job visible again after `delay_seconds`: a failed attempt that deserves another.
create function public.parse_jobs_retry(job bigint, delay_seconds integer)
returns void
language sql
volatile
set search_path = ''
as $$
  select from pgmq.set_vt('parse_jobs', job, delay_seconds);
$$;

-- How many jobs could be started now. The backstop asks this before starting the costly worker.
create function public.parse_jobs_waiting()
returns integer
language sql
stable
set search_path = ''
as $$
  select count(*)::integer from pgmq.q_parse_jobs where vt <= now();
$$;


-- ── replacing a paper's chunks, all at once ─────────────────────────────────────────────────
-- One transaction: a reader sees the old chunks or the new ones, never half, and running a job
-- twice cannot double them. The row lock makes a delete of the paper, or a second worker, wait.
-- Returns false, writing nothing, if the paper no longer exists.
create function public.replace_chunks(paper uuid, new_chunks jsonb)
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
    paper_id, ordinal, section, kind, is_reference, page_start, page_end, text, bboxes,
    embedding, embedding_model, chunker_version
  )
  select paper, n.ordinal, n.section, n.kind, n.is_reference, n.page_start, n.page_end, n.text,
         n.bboxes, n.embedding::extensions.vector, n.embedding_model, n.chunker_version
    from jsonb_to_recordset(new_chunks) as n (
      ordinal integer, section text, kind text, is_reference boolean, page_start integer,
      page_end integer, text text, bboxes jsonb, embedding text, embedding_model text,
      chunker_version text
    );
  return true;
end;
$$;

-- Supabase grants execute on new public functions to the API roles by default. Take it back.
revoke execute on function
  public.parse_jobs_read(integer, uuid),
  public.parse_jobs_done(bigint),
  public.parse_jobs_retry(bigint, integer),
  public.parse_jobs_waiting(),
  public.replace_chunks(uuid, jsonb)
from public, anon, authenticated;
grant execute on function
  public.parse_jobs_read(integer, uuid),
  public.parse_jobs_done(bigint),
  public.parse_jobs_retry(bigint, integer),
  public.parse_jobs_waiting(),
  public.replace_chunks(uuid, jsonb)
to service_role;


-- ── live progress ───────────────────────────────────────────────────────────────────────────
-- Realtime sends a subscriber an insert or update only if that subscriber's own token could
-- select the row, so the papers policy (D31) decides who hears what.
--
-- Deletes are different: Realtime cannot check a policy against a row that is gone, and would
-- send every subscriber the id of every deleted paper, whoever owned it. So the publication
-- carries no deletes at all. The library notices a deletion by reading again.
alter publication supabase_realtime add table public.papers;
alter publication supabase_realtime set (publish = 'insert, update');
