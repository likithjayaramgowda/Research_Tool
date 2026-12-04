-- Slice 1.2, Part 0: close the two gaps 1.1 left open (decisions open items 13 and 14).
--
-- ADDITIVE (D32): the code deployed before this migration keeps working. It only refuses a step
-- that an honest upload never takes (a file larger than it declared), and it overwrites a column
-- that code never sends.


-- ── the real size, checked where it cannot be skipped ───────────────────────────────────────
-- The 20 MiB a file and 50 MiB a student limits are counted from file_size_bytes, which is what
-- the browser SAID before uploading. Storage records what actually arrived in
-- storage.objects.metadata. A paper may now become "uploaded" (and so be queued and processed)
-- only if the stored file is no larger than declared.
--
-- Still NOT security definer (D22): it runs as the caller, who may read their own files.
--
-- It cannot also remove the oversized file: raising an error rolls the whole statement back,
-- and Storage forbids deleting from storage.objects with SQL anyway (its protect_objects_delete
-- trigger), because that would leave the bytes behind. The API's complete step removes it
-- through the Storage API; for someone who skips the API, the paper stays "uploading" and the
-- sweep of unfinished uploads removes row and file.
create or replace function private.guard_paper_status()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
declare
  stored_bytes bigint;
begin
  if current_user not in ('anon', 'authenticated') or new.status is not distinct from old.status then
    return new;
  end if;
  if old.status = 'uploading' and new.status = 'uploaded' then
    select (o.metadata ->> 'size')::bigint into stored_bytes
      from storage.objects o
     where o.bucket_id = 'papers' and o.name = old.storage_path;
    if found then
      -- OLD, not NEW: no API role may change file_size_bytes, and this does not rely on it.
      -- A missing size is refused too: coalesce turns "unknown" into "too large".
      if coalesce(stored_bytes <= old.file_size_bytes, false) then
        return new;
      end if;
      raise exception 'file_larger_than_declared' using errcode = '42501';
    end if;
  end if;
  raise exception 'status_change_refused' using errcode = '42501';
end;
$$;


-- ── when a paper was created is the database's word ─────────────────────────────────────────
-- The sweep removes papers still "uploading" two hours after they were created. An INSERT may
-- name any column, so without this a user who skips the API could date a paper in the future
-- and keep its row, and its file, for ever.
create or replace function private.stamp_new_paper()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
begin
  if current_user in ('anon', 'authenticated') then
    new.created_at := now();
    new.updated_at := now();
  end if;
  return new;
end;
$$;
revoke execute on function private.stamp_new_paper() from public, anon, authenticated;

create trigger papers_stamp_new
  before insert on public.papers
  for each row execute function private.stamp_new_paper();
