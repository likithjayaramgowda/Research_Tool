-- papers RLS policy (D31). Written by Likith Jayaram Gowda.
-- A paper belongs to a collection; a collection has an owner.
-- The demo collection has no owner (owner_id is null).
-- private.signed_in_uid() is the signed-in user's id, and NULL for anonymous
-- sessions. Because NULL = NULL is not true in SQL, "owner_id = signed_in_uid()"
-- is false for anonymous callers and for the demo, which keeps both out of
-- every write rule below.

-- SEE: your own papers, plus the demo papers.
-- Signed-in users must still see the demo, so a recruiter who upgrades from
-- the demo to Google doesn't lose what they were reading.
create policy "papers: see own and demo"
on public.papers
for select
to authenticated
using (
  exists (
    select 1
    from public.collections c
    where c.id = papers.collection_id
      and (
        c.owner_id = private.signed_in_uid()   -- the collection is mine
        or c.owner_id is null                  -- the collection is the demo
      )
  )
);

-- ADD: only into your own collection. Nobody adds to the demo; it is shared
-- by everyone, so anything added there would be public to everyone.
create policy "papers: add to own collection"
on public.papers
for insert
to authenticated
with check (
  exists (
    select 1
    from public.collections c
    where c.id = papers.collection_id
      and c.owner_id = private.signed_in_uid()
  )
);

-- DELETE: only your own papers. Nobody deletes demo papers.
create policy "papers: delete own"
on public.papers
for delete
to authenticated
using (
  exists (
    select 1
    from public.collections c
    where c.id = papers.collection_id
      and c.owner_id = private.signed_in_uid()
  )
);

-- CHANGE (rows): only your own papers, before and after the change.
create policy "papers: update own"
on public.papers
for update
to authenticated
using (
  exists (
    select 1 from public.collections c
    where c.id = papers.collection_id
      and c.owner_id = private.signed_in_uid()
  )
)
with check (
  exists (
    select 1 from public.collections c
    where c.id = papers.collection_id
      and c.owner_id = private.signed_in_uid()
  )
);

-- CHANGE (columns): RLS decides which rows; GRANT decides which columns.
-- Students may fix a title. Status, progress, file path and collection are
-- written only by the worker (service role), because a user-set status could
-- mark a half-processed paper ready, and a user-set path could point at
-- another student's PDF.
revoke update on public.papers from authenticated, anon;
grant update (title) on public.papers to authenticated;
