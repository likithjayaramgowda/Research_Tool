-- Slice 1.1, Part C: finishing an upload, and queueing the parse job. Amends D31 (approved by
-- the owner 2026-12-04): besides title, a user may update status, but only to take one step.
--
-- No service-role key (D22, D28) and no new security definer function: both triggers below run
-- as the caller, and are limited by what the caller is allowed to do.


-- ── a status for "the file is here" ─────────────────────────────────────────────────────────
alter table public.papers drop constraint papers_status_check;
alter table public.papers add constraint papers_status_check
  check (status in ('uploading', 'uploaded', 'reading', 'ready', 'failed'));


-- ── the one step a user may take: uploading -> uploaded, and only if the file exists ────────
-- D31 keeps status system-written so a user cannot mark a half-processed paper ready. The
-- completion call has only the user's token, so the column is granted and this trigger refuses
-- every change by an API role except that single, checkable step. The worker (service role) is
-- not an API role here and is unaffected.
create or replace function private.guard_paper_status()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
begin
  if current_user not in ('anon', 'authenticated') or new.status is not distinct from old.status then
    return new;
  end if;
  if old.status = 'uploading' and new.status = 'uploaded' and exists (
    select 1 from storage.objects o
    where o.bucket_id = 'papers' and o.name = old.storage_path
  ) then
    return new;
  end if;
  raise exception 'status_change_refused' using errcode = '42501';
end;
$$;
revoke execute on function private.guard_paper_status() from public, anon, authenticated;

create trigger papers_guard_status
  before update of status on public.papers
  for each row execute function private.guard_paper_status();

grant update (status) on public.papers to authenticated;


-- ── the parse queue ─────────────────────────────────────────────────────────────────────────
-- Consumed by the worker in slice 1.2; nothing reads it yet. A message is {"paper_id": ...}.
-- The worker must treat it as a hint and read the paper row itself: the paper may be gone.
create extension if not exists pgmq;
select pgmq.create('parse_jobs');

-- pgmq.send runs as the caller, so the caller needs to insert into the queue table. The `pgmq`
-- schema is not exposed by the REST API (supabase/config.toml: public and graphql_public), so
-- no browser can call it; row-level security limits it anyway to the caller's own paper that
-- has just been uploaded. SELECT on msg_id is what pgmq.send returns.
alter table pgmq.q_parse_jobs enable row level security;
grant usage on schema pgmq to authenticated;
grant insert, select (msg_id) on pgmq.q_parse_jobs to authenticated;

create or replace function private.may_queue_parse(message jsonb)
returns boolean
language sql
stable
set search_path = ''
as $$
  select exists (
    select 1
    from public.papers p
    join public.collections c on c.id = p.collection_id
    where p.id::text = message ->> 'paper_id'
      and p.status = 'uploaded'
      and c.owner_id = private.signed_in_uid()
  );
$$;
revoke execute on function private.may_queue_parse(jsonb) from public, anon;
grant execute on function private.may_queue_parse(jsonb) to authenticated;

create policy "parse_jobs: queue own uploaded paper" on pgmq.q_parse_jobs
  for insert to authenticated
  with check (private.may_queue_parse(message));
-- INSERT ... RETURNING also needs the new row to be selectable.
create policy "parse_jobs: see the id of what you queued" on pgmq.q_parse_jobs
  for select to authenticated
  using (private.may_queue_parse(message));

-- The job is queued by the status step itself, in the same transaction: a paper cannot become
-- "uploaded" without a job, and since the step happens once, there is one job per paper.
create or replace function private.queue_parse_job()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
begin
  if current_user = 'authenticated' then
    perform pgmq.send('parse_jobs', jsonb_build_object('paper_id', new.id));
  end if;
  return new;
end;
$$;
revoke execute on function private.queue_parse_job() from public, anon, authenticated;

create trigger papers_queue_parse_job
  after update of status on public.papers
  for each row when (old.status = 'uploading' and new.status = 'uploaded')
  execute function private.queue_parse_job();
