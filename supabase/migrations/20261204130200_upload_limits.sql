-- Slice 1.1, Part B: upload limits that two simultaneous requests cannot slip past, and Storage
-- that accepts a file only for a paper waiting for it. Both approved by the owner 2026-12-04.


-- ── per-student limits (R4) ─────────────────────────────────────────────────────────────────
-- The API checks these first, to answer with a readable error. It cannot make them stick: two
-- simultaneous requests would both pass its check, and anyone signed in can insert through
-- PostgREST without the API at all. So the insert itself takes a lock for this student, then
-- counts, in one transaction. A second insert for the same student waits for the first to
-- commit and then counts it; other students are not held up.
--
-- NOT security definer (D22): it runs as the caller, who can already read their own papers.
-- The numbers must equal packages/core/src/litlens_core/limits.py; a test enforces that.
create or replace function private.enforce_upload_limits()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
declare
  max_papers        constant integer := 30;
  max_student_bytes constant bigint  := 50 * 1024 * 1024;
  student           uuid;
  papers_held       integer;
  bytes_held        bigint;
begin
  select c.owner_id into student from public.collections c where c.id = new.collection_id;
  -- No student: the demo collection (only the service role writes it), or a collection the
  -- caller cannot see, which row-level security refuses right after this trigger.
  if student is null then
    return new;
  end if;

  -- Held until this transaction ends. Each statement below this line gets a fresh view of the
  -- database, so it sees whatever the previous holder of the lock committed.
  perform pg_advisory_xact_lock(hashtextextended('litlens.uploads:' || student::text, 0));

  select count(*), coalesce(sum(p.file_size_bytes), 0)
    into papers_held, bytes_held
    from public.papers p
    join public.collections c on c.id = p.collection_id
   where c.owner_id = student;

  -- PT409: PostgREST answers HTTP 409 and passes the message through as the reason.
  if papers_held >= max_papers then
    raise exception 'paper_limit_reached' using errcode = 'PT409';
  end if;
  if bytes_held + new.file_size_bytes > max_student_bytes then
    raise exception 'storage_limit_reached' using errcode = 'PT409';
  end if;
  return new;
end;
$$;
revoke execute on function private.enforce_upload_limits() from public, anon, authenticated;

create trigger papers_enforce_upload_limits
  before insert on public.papers
  for each row execute function private.enforce_upload_limits();

comment on column public.papers.file_size_bytes is
  'The size the browser DECLARED before uploading; the 50 MiB total is counted from it. The '
  'worker (slice 1.2) must compare it with the stored object (decisions open item 13).';


-- ── Storage: a file only for a waiting paper ────────────────────────────────────────────────
-- Slice 0.3 let a signed-in user upload any number of files into their own folder, with no row
-- and so no limit. Now the only path that accepts a file is the one of the caller's own paper
-- that is still waiting for it, and nothing can be overwritten (the replace policy goes).
--
-- Not covered, because Storage checks this when a signed upload URL is ISSUED, not when it is
-- used: a URL issued for a waiting paper still works for two hours if that paper is deleted
-- first. The API removes such stray files when it next sees the user.
drop policy "papers bucket: upload to own folder" on storage.objects;
drop policy "papers bucket: replace in own folder" on storage.objects;

create policy "papers bucket: upload for a waiting paper" on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'papers'
    and (storage.foldername(name))[1] = (select private.signed_in_uid())::text
    and exists (
      select 1 from public.papers p
      where p.storage_path = objects.name
        and p.status = 'uploading'
    )
  );
