-- Slice 1.1: a guard beside the hand-written papers policy (D31). Approved by the owner
-- 2026-12-04.
--
-- D31 says status, progress and file path are system-written. The column grant enforces that
-- for UPDATE, but an INSERT may name any column, and anyone signed in can call PostgREST with
-- their own token, skipping the API. Without this, a user could create a row in their own
-- collection that is already 'ready', or whose path points into another student's folder (which
-- the worker, holding the service role, would then read); or delete a row and re-insert it to
-- get any status they like.
--
-- RESTRICTIVE: it is ANDed with the permissive policy "papers: add to own collection", so it can
-- only ever narrow what that allows, never widen it.
create policy "papers: new rows start empty"
on public.papers
as restrictive
for insert
to authenticated
with check (
  status = 'uploading'
  and progress = 0
  and error is null
  and page_count is null
  and storage_path = (select private.signed_in_uid())::text || '/' || id::text || '.pdf'
);
