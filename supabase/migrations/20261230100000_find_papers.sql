-- Slice D44: find papers.
--
-- * `paper_search` is a new kind for record_usage: 20 a day signed in, 5 for demo sessions. A
--   search costs no Groq tokens, so (like an embedding) it is counted per session only.
-- * `source_gates`: the sources' own limits are for the whole site (arXiv: one request every three
--   seconds on one connection, for all our machines together), and Vercel runs many copies of the
--   API, so the turn is taken here, in one statement, not in memory.
-- * `paper_search_cache`: results kept for a day, keyed by source and normalised query, with no
--   student id. Anyone signed in (a demo session too) may write a row, so every row carries a
--   signature the API makes with a secret and checks on reading; a row that does not check is
--   ignored. Rows cannot be changed, only deleted once a day old.
-- * papers: where an added paper came from and under which licence.
--
-- NOTE FOR THE MERGE: `record_usage` and `daily_allowance` below are main's versions plus the new
-- kind. When the paper-cards migration (20261229090000) is on main, this file must carry its
-- `paper_card` branches too, or this later migration would drop them.

alter table public.usage_daily
  add column paper_searches integer not null default 0 check (paper_searches >= 0);

create or replace function private.daily_allowance(kind text, anonymous boolean)
returns integer
language sql
immutable
set search_path = ''
as $$
  select case
    when kind = 'question'  and anonymous     then 3   -- D8: a small live-question allowance
    when kind = 'question'  and not anonymous then 10  -- D24a
    when kind = 'gap_check' and anonymous     then 0   -- demo visitors cannot run Gap Checks
    when kind = 'gap_check' and not anonymous then 1   -- D24a; ~30K tokens each
    -- Four times the questions: one embedding per question, with room for retries.
    when kind = 'embedding' and anonymous     then 10
    when kind = 'embedding' and not anonymous then 40
    -- D44: searching for papers. Demo sessions may search (not add) a little; no Groq tokens.
    when kind = 'paper_search' and anonymous     then 5
    when kind = 'paper_search' and not anonymous then 20
  end;
$$;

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

  if kind = 'paper_search' then
    -- Slice D44: a search of the scholarly sources. It costs no Groq tokens, so like an embedding
    -- it is metered per session only and never touches the global question ceiling. A cached
    -- result still counts: the allowance protects the sources, and the cache is not the student's.
    insert into public.usage_daily as u (user_id, day, paper_searches)
    values (caller, today, 1)
    on conflict (user_id, day) do update
      set paper_searches = u.paper_searches + 1
      where u.paper_searches < allowance
    returning u.paper_searches into used;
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

-- ── the sources' turns ──────────────────────────────────────────────────────────────────────
create table private.source_gates (
  source   text primary key check (source in ('arxiv', 'openalex', 'semanticscholar')),
  next_at  timestamptz not null
);
alter table private.source_gates enable row level security;
revoke all on private.source_gates from public, anon, authenticated;

-- Take the next free turn at a source. Returns how many milliseconds to wait before calling it,
-- or NULL if the line is already longer than `longest_wait` (nothing is reserved then, so a flood
-- of calls cannot push the line out for everyone: it never grows past that length).
create function private.take_source_turn(wanted text, longest_wait integer default 9000)
returns integer
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  gap     interval;
  slot    timestamptz;
begin
  if auth.uid() is null then
    raise exception 'a turn needs a session' using errcode = '42501';
  end if;
  gap := case wanted
           when 'arxiv' then interval '3 seconds'            -- arXiv: one request every 3 seconds
           when 'semanticscholar' then interval '1 second'   -- 1 request a second with a key
           when 'openalex' then interval '40 milliseconds'   -- 30 a second with a key
         end;
  if gap is null then
    raise exception 'unknown source: %', wanted using errcode = '22023';
  end if;
  longest_wait := least(greatest(coalesce(longest_wait, 9000), 0), 30000);
  insert into private.source_gates as g (source, next_at)
  values (wanted, clock_timestamp() + gap)
  on conflict (source) do update
    set next_at = greatest(g.next_at, clock_timestamp()) + gap
    where g.next_at - clock_timestamp() <= make_interval(secs => longest_wait / 1000.0)
  returning g.next_at - gap into slot;
  if slot is null then
    return null;
  end if;
  return greatest(0, ceil(extract(epoch from (slot - clock_timestamp())) * 1000))::integer;
end;
$$;
revoke execute on function private.take_source_turn(text, integer) from public, anon;
grant execute on function private.take_source_turn(text, integer) to authenticated;

create function public.take_source_turn(wanted text, longest_wait integer default 9000)
returns integer
language sql
volatile
security invoker
set search_path = ''
as $$ select private.take_source_turn(wanted, longest_wait) $$;
revoke execute on function public.take_source_turn(text, integer) from public, anon;
grant execute on function public.take_source_turn(text, integer) to authenticated;


-- ── the cache of searches ───────────────────────────────────────────────────────────────────
create table public.paper_search_cache (
  source     text not null check (source in ('openalex', 'arxiv', 'semanticscholar')),
  query_key  text not null check (char_length(query_key) between 1 and 300),
  results    jsonb not null
    check (jsonb_typeof(results) = 'array' and octet_length(results::text) <= 400000),
  signature  text not null check (char_length(signature) = 64),
  fetched_at timestamptz not null default now(),
  primary key (source, query_key)
);
alter table public.paper_search_cache enable row level security;

-- Every row is readable (a student must be able to see a stale row to clear it: a delete needs the
-- row to be visible); the API asks only for rows from the last day.
create policy "paper_search_cache: read" on public.paper_search_cache
  for select to authenticated
  using (true);
create policy "paper_search_cache: add a fresh one" on public.paper_search_cache
  for insert to authenticated
  with check (fetched_at between now() - interval '1 minute' and now() + interval '1 minute');
create policy "paper_search_cache: clear a stale one" on public.paper_search_cache
  for delete to authenticated
  using (fetched_at <= now() - interval '1 day');
-- Supabase's default privileges give API roles every right, TRUNCATE (which ignores RLS) included.
revoke all on public.paper_search_cache from anon, authenticated;
grant select, insert, delete on public.paper_search_cache to authenticated;


-- ── where an added paper came from ──────────────────────────────────────────────────────────
alter table public.papers
  add column licence text,
  add column source text check (source in ('openalex', 'arxiv', 'semanticscholar')),
  add column source_url text check (source_url is null or source_url like 'https://%'),
  -- Which copy was added: the host that served the file ("aclanthology.org" for a paper whose best
  -- open copy OpenAlex holds from there, "arxiv.org" for arXiv's). Plain host names only.
  add column copy_host text check (copy_host is null or copy_host ~ '^[a-z0-9]([a-z0-9.-]{0,98}[a-z0-9])?$');
comment on column public.papers.licence is
  'The licence of the copy that was downloaded (D44): cc-by, cc-by-sa or cc0; null for an upload.';
comment on column public.papers.source is 'Which source the copy of an added paper came from (D44).';
comment on column public.papers.copy_host is 'The host that served the added copy (D44), so which copy was added is on record.';
