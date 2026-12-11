-- Topics (D40): several libraries per student, several demo topics.
--
-- A topic IS a collection. Papers, search, @-mentions and saved questions already belong to one,
-- and R4's limits and the monthly caps are already counted per student across all of theirs.
--
-- ADDITIVE (D32): the code live before this keeps working. It reads the one demo collection by
-- its id, which keeps that id; it creates student collections with only an owner and a name,
-- which is still allowed; it calls replace_demo_answers with one argument, which still works.


-- ── several demo topics ─────────────────────────────────────────────────────────────────────
-- D40 replaces D21's "exactly one demo collection".
drop index public.collections_one_demo_idx;

-- Only demo topics use these. `published`: shown on /demo. A new topic is filled and its answers
-- reviewed before anyone sees it.
alter table public.collections
  add column slug      text check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  add column position  smallint not null default 0,
  add column published boolean not null default false;
alter table public.collections
  add constraint collections_topic_fields_are_the_demos
    check (is_demo or (slug is null and position = 0 and not published));
create unique index collections_slug_idx on public.collections (slug) where slug is not null;

update public.collections
   set name = 'RAG and LLM evaluation', slug = 'rag', position = 1, published = true
 where id = '00000000-0000-0000-0000-0000000000de';


-- ── prepared answers belong to a topic ──────────────────────────────────────────────────────
alter table public.demo_answers
  add column collection_id uuid not null default '00000000-0000-0000-0000-0000000000de'
    references public.collections (id) on delete cascade;
alter table public.demo_answers
  drop constraint demo_answers_position_key,
  drop constraint demo_answers_question_key,
  add constraint demo_answers_topic_position_key unique (collection_id, position),
  add constraint demo_answers_topic_question_key unique (collection_id, question);

-- Replaces ONE topic's answers, still in one transaction. Without `topic` it means the first
-- demo topic, as before.
drop function public.replace_demo_answers(jsonb);
create function public.replace_demo_answers(
  new_answers jsonb,
  topic       uuid default '00000000-0000-0000-0000-0000000000de'
)
returns integer
language plpgsql
security invoker
set search_path = ''
as $$
declare
  added integer;
begin
  if not exists (select 1 from public.collections c where c.id = topic and c.is_demo) then
    raise exception 'not_a_demo_topic';
  end if;
  delete from public.demo_answers d where d.collection_id = topic;
  insert into public.demo_answers
    (id, collection_id, position, question, answer, model, prompt_version, created_at)
  select coalesce(r.id, gen_random_uuid()), topic, r.position, r.question, r.answer, r.model,
         r.prompt_version, coalesce(r.created_at, now())
  from jsonb_to_recordset(new_answers) as r(
    id uuid, position smallint, question text, answer jsonb, model text,
    prompt_version text, created_at timestamptz
  );
  get diagnostics added = row_count;
  return added;
end;
$$;
revoke all on function public.replace_demo_answers(jsonb, uuid) from public, anon, authenticated;
grant execute on function public.replace_demo_answers(jsonb, uuid) to service_role;


-- ── what a student may do with a topic ──────────────────────────────────────────────────────
-- The row rules from slice 0.3 stay: create, change and delete only your own, never the demo,
-- and nothing at all for an anonymous session (signed_in_uid() is NULL for it). RLS decides
-- ROWS; these grants decide COLUMNS. A student names a topic and may rename it. Nothing else
-- about it is theirs to write.
revoke insert, update on public.collections from anon, authenticated;
grant insert (id, owner_id, name) on public.collections to authenticated;
grant update (name) on public.collections to authenticated;

-- NOT VALID: checked on every write from now on, without re-reading old rows.
alter table public.collections
  add constraint collections_topic_name_length
    check (is_demo or length(btrim(name)) between 1 and 60) not valid;


-- ── at most 10 topics each ──────────────────────────────────────────────────────────────────
-- Like the upload limits (R4): the lock makes two simultaneous inserts count each other, and it
-- is in the database because anyone signed in can insert through PostgREST without the API.
-- NOT security definer (D22): the caller can already read their own collections.
-- The number must equal MAX_TOPICS in packages/core/src/litlens_core/limits.py; a test checks.
create function private.enforce_topic_limit()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
declare
  max_topics constant integer := 10;
begin
  perform pg_advisory_xact_lock(hashtextextended('litlens.topics:' || new.owner_id::text, 0));
  if (select count(*) from public.collections c where c.owner_id = new.owner_id) >= max_topics
  then
    raise exception 'topic_limit_reached' using errcode = 'PT409';
  end if;
  return new;
end;
$$;
revoke execute on function private.enforce_topic_limit() from public, anon, authenticated;

create trigger collections_enforce_topic_limit
  before insert on public.collections
  for each row when (new.owner_id is not null)
  execute function private.enforce_topic_limit();


-- ── existing libraries ──────────────────────────────────────────────────────────────────────
-- Every student's papers are already in one collection, so "moving them into a default topic"
-- is giving that collection its new name.
update public.collections set name = 'My papers' where not is_demo and name = 'My library';
