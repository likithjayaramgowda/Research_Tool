-- Slice 2.7: guardrails (D39, ADR 0025).
--
--   1. at most 100 papers a month are processed, across the whole site;
--   2. at most 25 student libraries hold papers;
--   3. one question in flight per session;
--   4. the demo cannot be deleted, not even by the service role;
--   5. what the daily clean-up deletes (D9), and which files it may remove;
--   6. a demo session's visits are recorded, so the clean-up knows which are unused.
--
-- ADDITIVE (D32): new columns with defaults, new tables, functions and triggers, and one
-- function replaced with the same arguments. The code deployed before this keeps working.
--
-- On `security definer` (D22). `record_usage` stays the only such function that the API can
-- reach in `public`. The caps and the question slot need to count or keep things the caller may
-- not read or write, so they are `security definer` functions in the `private` schema, which
-- the REST API does not expose. None takes a user id: each acts for auth.uid() only. A pgTAP
-- check now lists every such function in `private` too.


-- ── 1 and 2: the two site-wide caps ─────────────────────────────────────────────────────────
-- Tunable like the question ceiling (D24b):
--   update private.quota_settings set monthly_parse_cap = 120;
alter table private.quota_settings
  add column monthly_parse_cap  integer not null default 100 check (monthly_parse_cap >= 0),
  add column active_library_cap integer not null default 25  check (active_library_cap >= 0);

-- How many papers were sent for processing in each month (UTC). It only goes up: deleting a
-- paper does not give back the worker time it used.
create table private.parse_month (
  month   date primary key,
  papers  integer not null check (papers >= 0)
);
alter table private.parse_month enable row level security;
revoke all on private.parse_month from public, anon, authenticated;

-- Refuses a new paper BEFORE anything is stored: the upload intent creates the row first, so a
-- refusal here means no row, no signed URL and no file. PT409: PostgREST answers 409 and passes
-- the message through as the reason, like the per-student limits.
--
-- It only speaks about the caller's own library. A row aimed anywhere else is left for
-- row-level security to refuse, and the service role (the demo's papers) is not capped.
create function private.enforce_site_caps()
returns trigger
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  student  uuid;
  settings private.quota_settings;
begin
  select c.owner_id into student from public.collections c where c.id = new.collection_id;
  if student is null or student is distinct from private.signed_in_uid() then
    return new;
  end if;
  select * into settings from private.quota_settings;

  if coalesce((select m.papers from private.parse_month m
                where m.month = date_trunc('month', now() at time zone 'utc')::date), 0)
     >= settings.monthly_parse_cap then
    raise exception 'processing_full' using errcode = 'PT409';
  end if;

  -- A library that already holds a paper is one of the 25 and may add more. Only a first paper
  -- takes a new place, and first papers queue behind one lock, so two students cannot both
  -- take the last place.
  if not exists (select 1 from public.papers p
                   join public.collections c on c.id = p.collection_id
                  where c.owner_id = student) then
    perform pg_advisory_xact_lock(hashtextextended('litlens.libraries', 0));
    if (select count(distinct c.owner_id) from public.papers p
          join public.collections c on c.id = p.collection_id
         where c.owner_id <> student)
       >= settings.active_library_cap then
      raise exception 'libraries_full' using errcode = 'PT409';
    end if;
  end if;
  return new;
end;
$$;
revoke execute on function private.enforce_site_caps() from public, anon, authenticated;

create trigger papers_enforce_site_caps
  before insert on public.papers
  for each row execute function private.enforce_site_caps();

-- Counts a paper at the step that queues it for the worker, which is what costs money, and
-- refuses that step once the month is full. Several uploads can be waiting when the last place
-- goes, so the check above is not enough on its own. The single statement locks the month's row
-- and re-reads it, so simultaneous uploads cannot both take the last place.
create function private.count_parse()
returns trigger
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  counted integer;
begin
  if (select c.owner_id from public.collections c where c.id = new.collection_id)
     is distinct from private.signed_in_uid() then
    return new;  -- the worker, or the owner's own scripts: not a student's upload
  end if;
  insert into private.parse_month as m (month, papers)
  select date_trunc('month', now() at time zone 'utc')::date, 1
    from private.quota_settings s
   where s.monthly_parse_cap >= 1
  on conflict (month) do update
    set papers = m.papers + 1
    where m.papers < (select s.monthly_parse_cap from private.quota_settings s)
  returning m.papers into counted;
  if counted is null then
    raise exception 'processing_full' using errcode = 'PT409';
  end if;
  return new;
end;
$$;
revoke execute on function private.count_parse() from public, anon, authenticated;

create trigger papers_count_parse
  after update of status on public.papers
  for each row when (old.status = 'uploading' and new.status = 'uploaded')
  execute function private.count_parse();


-- ── 3: one question in flight per session ───────────────────────────────────────────────────
-- The API runs as many separate copies, so "is one already running?" can only be answered here.
-- A slot expires by itself, so a request that died cannot lock its owner out.
create table private.questions_in_flight (
  user_id     uuid primary key references auth.users (id) on delete cascade,
  token       uuid not null,
  expires_at  timestamptz not null
);
alter table private.questions_in_flight enable row level security;
revoke all on private.questions_in_flight from public, anon, authenticated;

-- Take the caller's slot: a fresh token, or NULL if a question of theirs is still running.
create function private.take_question_slot()
returns uuid
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  caller uuid := auth.uid();
  taken  uuid;
begin
  if caller is null then
    raise exception 'a question slot needs a session' using errcode = '42501';
  end if;
  insert into private.questions_in_flight as q (user_id, token, expires_at)
  values (caller, gen_random_uuid(), now() + interval '2 minutes')
  on conflict (user_id) do update
    set token = excluded.token, expires_at = excluded.expires_at
    where q.expires_at <= now()
  returning q.token into taken;
  return taken;
end;
$$;

-- Give it back. Only whoever holds the token can: the API never sends it to the browser, so a
-- student calling this directly cannot free the slot under a question that is still running.
create function private.free_question_slot(held uuid)
returns boolean
language plpgsql
volatile
security definer
set search_path = ''
as $$
begin
  delete from private.questions_in_flight q where q.user_id = auth.uid() and q.token = held;
  return found;
end;
$$;
revoke execute on function private.take_question_slot(), private.free_question_slot(uuid)
  from public, anon;
grant execute on function private.take_question_slot(), private.free_question_slot(uuid)
  to authenticated;

-- The doors the REST API can see. They run as the caller.
create function public.begin_question()
returns uuid
language sql
volatile
security invoker
set search_path = ''
as $$ select private.take_question_slot() $$;

create function public.end_question(held uuid)
returns boolean
language sql
volatile
security invoker
set search_path = ''
as $$ select private.free_question_slot(held) $$;

revoke execute on function public.begin_question(), public.end_question(uuid) from public, anon;
grant execute on function public.begin_question(), public.end_question(uuid) to authenticated;


-- ── 4: the demo cannot be deleted ───────────────────────────────────────────────────────────
-- Row-level security does not apply to the service role, and the demo collection is created by a
-- migration that never runs again (open item 4). Triggers apply to everyone.
create function private.guard_demo_collection()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
begin
  if tg_op = 'DELETE' then
    raise exception 'demo_protected: the demo collection cannot be deleted' using errcode = 'PT409';
  end if;
  if not new.is_demo then
    raise exception 'demo_protected: the demo collection stays the demo' using errcode = 'PT409';
  end if;
  return new;
end;
$$;
revoke execute on function private.guard_demo_collection() from public, anon, authenticated;

create trigger collections_guard_demo
  before delete or update of is_demo on public.collections
  for each row when (old.is_demo)
  execute function private.guard_demo_collection();

-- A demo paper that a published answer cites cannot be deleted, or moved out of the demo: the
-- answer's chips would point at nothing. To remove such a paper, publish new answers first.
create function private.guard_cited_demo_paper()
returns trigger
language plpgsql
volatile
set search_path = ''
as $$
begin
  if exists (select 1 from public.collections c where c.id = old.collection_id and c.is_demo)
     and (tg_op = 'DELETE' or new.collection_id is distinct from old.collection_id)
     and exists (
       select 1
         from public.demo_answers d
        cross join lateral jsonb_array_elements(d.answer) as sentence
        cross join lateral jsonb_array_elements_text(
          coalesce(sentence -> 'citations', '[]'::jsonb)) as cited
         join public.chunks k on k.id::text = cited
        where k.paper_id = old.id
     ) then
    raise exception 'demo_protected: a published demo answer cites this paper'
      using errcode = 'PT409';
  end if;
  return case when tg_op = 'DELETE' then old else new end;
end;
$$;
revoke execute on function private.guard_cited_demo_paper() from public, anon, authenticated;

create trigger papers_guard_cited_demo
  before delete or update of collection_id on public.papers
  for each row execute function private.guard_cited_demo_paper();


-- ── 5: the daily clean-up (D9) ──────────────────────────────────────────────────────────────
-- Run by the worker, with the service role, once a day. It deletes the papers (and so, by
-- cascade, the chunks) of students not seen for MORE than 30 days. The account, its library and
-- its saved questions stay. Returns counts only, so nothing that identifies anyone is logged.
-- With dry_run it counts what it would delete and changes nothing.
create function public.delete_stale_papers(dry_run boolean default false)
returns jsonb
language plpgsql
volatile
security invoker
set search_path = ''
as $$
declare
  cutoff    constant timestamptz := now() - interval '30 days';
  doomed    uuid[];
  libraries integer;
  passages  integer;
begin
  -- Locked until the end, so a student who comes back this very moment waits.
  perform 1 from public.profiles o where o.last_active_at < cutoff for update;

  select coalesce(array_agg(p.id), '{}'), count(distinct c.id)
    into doomed, libraries
    from public.papers p
    join public.collections c on c.id = p.collection_id
    join public.profiles o on o.id = c.owner_id
   where not c.is_demo            -- never the demo, whatever else is true of it
     and o.last_active_at < cutoff;

  select count(*) into passages from public.chunks k where k.paper_id = any(doomed);

  if not dry_run then
    delete from public.papers p where p.id = any(doomed);
  end if;
  return jsonb_build_object(
    'libraries', libraries, 'papers', cardinality(doomed), 'chunks', passages);
end;
$$;

-- Files in the bucket that no paper points at: the ones just orphaned above, and any left by an
-- earlier run that failed half-way. A file is only ever stored after its paper exists, so such a
-- file is rubbish. The demo's folder is never listed.
create function public.orphaned_files()
returns setof text
language sql
stable
security invoker
set search_path = ''
as $$
  select o.name
    from storage.objects o
   where o.bucket_id = 'papers'
     and o.name not like 'demo/%'
     and not exists (select 1 from public.papers p where p.storage_path = o.name)
   order by o.name
   limit 1000
$$;

revoke execute on function public.delete_stale_papers(boolean), public.orphaned_files()
  from public, anon, authenticated;
grant execute on function public.delete_stale_papers(boolean), public.orphaned_files()
  to service_role;


-- ── 6: demo visits are recorded ─────────────────────────────────────────────────────────────
-- record_usage, unchanged except for the branch marked "Slice 2.7". Same arguments, so the
-- grants stay.
create or replace function public.record_usage(kind text, amount integer default 1)
returns jsonb
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  caller    uuid    := auth.uid();
  anonymous boolean := coalesce((auth.jwt() ->> 'is_anonymous')::boolean, false);
  today     date    := (now() at time zone 'utc')::date;
  allowance integer;
  weight    integer;
  used      integer;
  charged   integer;
  asked     integer;
  checked   integer;
  total     integer;
begin
  if caller is null then
    raise exception 'record_usage needs a session' using errcode = '42501';
  end if;

  -- ── how much (slice 2.2) ────────────────────────────────────────────────────────────────
  -- `amount` says HOW MUCH of a kind, never whose: the owner is always auth.uid(). Questions,
  -- Gap Checks, embeddings and activity are one at a time; token counts arrive in bulk, but a
  -- single call is capped at the most one model call can use (8K tokens a minute on Groq's free
  -- tier, so 50,000 is already generous), so a bad caller cannot write an absurd number.
  if kind in ('input_tokens', 'output_tokens') then
    if amount is null or amount < 1 or amount > 50000 then
      raise exception 'token amount must be between 1 and 50000' using errcode = '22023';
    end if;
  elsif amount is distinct from 1 then
    raise exception '% is counted one at a time', kind using errcode = '22023';
  end if;

  if kind = 'input_tokens' then
    -- Tokens are recorded, not metered: the allowance is still counted in questions (D24a).
    insert into public.usage_daily as u (user_id, day, input_tokens)
    values (caller, today, amount)
    on conflict (user_id, day) do update set input_tokens = u.input_tokens + amount
    returning u.input_tokens into total;
    return to_jsonb(total);
  elsif kind = 'output_tokens' then
    insert into public.usage_daily as u (user_id, day, output_tokens)
    values (caller, today, amount)
    on conflict (user_id, day) do update set output_tokens = u.output_tokens + amount
    returning u.output_tokens into total;
    return to_jsonb(total);
  end if;

  if kind = 'activity' then
    if not anonymous then
      update public.profiles set last_active_at = now() where id = caller;
    else
      -- Slice 2.7: a demo session has no profile to stamp, so today's usage row (all zeros if
      -- it asks nothing) records that it was used. The clean-up deletes a demo session only
      -- after 7 days without one, so reading the demo counts, as reading a library does (D25).
      insert into public.usage_daily (user_id, day) values (caller, today)
      on conflict (user_id, day) do nothing;
    end if;
    -- What the caller may use today and has used, so the UI never keeps its own copy of the
    -- allowances (D25). The allowances come from private.daily_allowance, the same source the
    -- metered kinds are checked against.
    select u.questions, u.gap_checks into asked, checked
      from public.usage_daily u where u.user_id = caller and u.day = today;
    return jsonb_build_object(
      'questions', private.allowance_summary(
        private.daily_allowance('question', anonymous), coalesce(asked, 0)),
      'gap_checks', private.allowance_summary(
        private.daily_allowance('gap_check', anonymous), coalesce(checked, 0))
    );
  end if;

  allowance := private.daily_allowance(kind, anonymous);
  if allowance is null then
    raise exception 'unknown usage kind: %', kind using errcode = '22023';
  end if;
  if allowance <= 0 then
    perform private.refuse('allowance_spent');
  end if;

  if kind = 'embedding' then
    -- Embedding a question is cheap but not free (Edge Function invocations and CPU), and the
    -- function is reachable with any session's own token. So it is metered per caller, in one
    -- statement like the questions, and has no global counter: the cap per session is the
    -- protection. A refused call charges nothing.
    insert into public.usage_daily as u (user_id, day, embeddings)
    values (caller, today, 1)
    on conflict (user_id, day) do update
      set embeddings = u.embeddings + 1
      where u.embeddings < allowance
    returning u.embeddings into used;
    if used is null then
      perform private.refuse('allowance_spent');
    end if;
    return to_jsonb(allowance - used);
  end if;

  select case when kind = 'gap_check' then s.gap_check_weight else 1 end
    into weight
    from private.quota_settings s;

  -- ONE statement charges both counters, so two simultaneous requests cannot both take the last
  -- unit of either. Each upsert locks its row, and its WHERE re-checks the limit on the locked,
  -- current value. `overall` only runs if `personal` charged something; when either WHERE fails
  -- its CTE returns no row, and the matching variable stays NULL.
  if kind = 'question' then
    with personal as (
      insert into public.usage_daily as u (user_id, day, questions)
      values (caller, today, 1)
      on conflict (user_id, day) do update
        set questions = u.questions + 1
        where u.questions < allowance
      returning u.questions
    ), overall as (
      insert into private.usage_global as g (day, weighted, ceiling)
      select today, weight, s.daily_ceiling
        from private.quota_settings s
       where exists (select 1 from personal) and weight <= s.daily_ceiling
      on conflict (day) do update
        set weighted = g.weighted + excluded.weighted
        where g.weighted + excluded.weighted <= g.ceiling
      returning g.weighted
    )
    select (select questions from personal), (select weighted from overall)
      into used, charged;
  else  -- 'gap_check': daily_allowance has already rejected every other kind
    with personal as (
      insert into public.usage_daily as u (user_id, day, gap_checks)
      values (caller, today, 1)
      on conflict (user_id, day) do update
        set gap_checks = u.gap_checks + 1
        where u.gap_checks < allowance
      returning u.gap_checks
    ), overall as (
      insert into private.usage_global as g (day, weighted, ceiling)
      select today, weight, s.daily_ceiling
        from private.quota_settings s
       where exists (select 1 from personal) and weight <= s.daily_ceiling
      on conflict (day) do update
        set weighted = g.weighted + excluded.weighted
        where g.weighted + excluded.weighted <= g.ceiling
      returning g.weighted
    )
    select (select gap_checks from personal), (select weighted from overall)
      into used, charged;
  end if;

  if used is null then
    perform private.refuse('allowance_spent');
  end if;
  if charged is null then
    -- Raising aborts the whole call, which also undoes the personal charge made above, so a
    -- refused call leaves both counters exactly as they were.
    perform private.refuse('ceiling_reached');
  end if;

  -- Anonymous sessions have no profile (D21), so this only ever touches a real user's row.
  if not anonymous then
    update public.profiles set last_active_at = now() where id = caller;
  end if;

  return to_jsonb(allowance - used);
end;
$$;
