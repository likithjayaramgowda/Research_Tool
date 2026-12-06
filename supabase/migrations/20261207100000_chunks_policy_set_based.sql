-- chunks policy, rewritten to be set-based (ADR 0020 section 5). SAME rows visible, far cheaper.
--
-- BEFORE: using (private.can_read_collection(private.paper_collection(paper_id)))
--   Two `security definer` function calls PER ROW, and Postgres cannot see inside them, so it
--   cannot plan around them. A search over a 30-paper library paid about 170 ms for this alone.
--
-- AFTER: using (exists (select 1 from public.papers p where p.id = chunks.paper_id))
--   Postgres joins chunks to the papers the caller may already see, once, using the papers index.
--   The papers policy (D31) decides which those are: the caller's own papers, and the demo's.
--
-- WHY THE VISIBLE SET IS THE SAME. The old test was "the paper's collection is the demo, or is
-- owned by the caller" (can_read_collection). The papers policy says "the paper's collection is
-- owned by the caller, or has no owner". A collection has no owner exactly when it is the demo:
-- the table's own check constraint says (is_demo and owner_id is null) or (not is_demo and
-- owner_id is not null). And `owner_id = signed_in_uid()` is false for anonymous sessions in both.
-- supabase/tests/database/chunks_policy.test.sql proves it on data, for an owner, another
-- student, an anonymous session and a stranger, by running the old rule and the new policy side
-- by side.
--
-- It is not `security definer` and adds no function. Replacing a policy with one that shows the
-- same rows is backward compatible: the code that is live today works before and after (D32).
drop policy "chunks: readable with the collection" on public.chunks;

create policy "chunks: readable with the collection" on public.chunks
  for select to authenticated
  using (exists (select 1 from public.papers p where p.id = chunks.paper_id));
