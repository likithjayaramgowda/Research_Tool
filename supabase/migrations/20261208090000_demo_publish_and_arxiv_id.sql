-- Publishing demo answers in one transaction, and the arXiv ID of a paper.
--
-- ADDITIVE (D32): one new nullable column and one new function. The code deployed before this
-- ignores both, so this goes to hosted first, then the code that reads and calls them.

-- ── the arXiv ID ────────────────────────────────────────────────────────────────────────────
-- The ID a paper prints for itself, without its version ("2309.15217", "hep-th/9901001").
-- A paper with one and no journal is cited as a preprint. Written by the worker. A student may
-- change only `title` (D31); the check keeps anything but an ID out of a row they insert.
alter table public.papers
  add column arxiv_id text
  check (arxiv_id ~ '^([0-9]{4}\.[0-9]{4,5}|[A-Za-z-]+(\.[A-Za-z]{2})?/[0-9]{7})$');

comment on column public.papers.arxiv_id is
  'The arXiv ID the paper prints for itself, without a version. NULL if none was found (D20).';

-- ── publishing the demo answers ─────────────────────────────────────────────────────────────
-- Removes every precomputed answer and inserts the new set. A function body is one transaction:
-- if any row is refused, the old answers stay, and a visitor never sees half a set or none.
-- `id` and `created_at` may be given (to put an earlier set back); otherwise they are filled in.
create function public.replace_demo_answers(new_answers jsonb)
returns integer
language plpgsql
security invoker
set search_path = ''
as $$
declare
  added integer;
begin
  delete from public.demo_answers where true;
  insert into public.demo_answers
    (id, position, question, answer, model, prompt_version, created_at)
  select coalesce(r.id, gen_random_uuid()), r.position, r.question, r.answer, r.model,
         r.prompt_version, coalesce(r.created_at, now())
  from jsonb_to_recordset(new_answers) as r(
    id uuid, position smallint, question text, answer jsonb, model text,
    prompt_version text, created_at timestamptz
  );
  get diagnostics added = row_count;
  return added;
end;
$$;

-- The worker only (D31): no session of any kind may call it.
revoke all on function public.replace_demo_answers(jsonb) from public, anon, authenticated;
grant execute on function public.replace_demo_answers(jsonb) to service_role;
