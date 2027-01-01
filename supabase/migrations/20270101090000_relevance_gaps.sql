-- Slice 3.2 and 3.3: relevance to the topic, and research gaps (R8, R6a, R6b).
--
-- Written last, as the prompt asks: it rewrites `record_usage` and `daily_allowance`, so it is
-- dated after the paper-cards migration (20261229090000) and the Find papers migration
-- (20261230100000), and carries every kind of both. (On this branch only the cards' kinds exist;
-- the rebase adds `paper_search`. The table-count test is then updated too.)
--
-- * Two new metered kinds, 0 for demo sessions, weight 1 against the global ceiling, charged in
--   one statement with it (like questions and cards), never refunded:
--     `relevance`  10 a day. One call judges up to 4 papers (about 4K tokens).
--     `gaps`       12 a day. One paper's stated gaps, or one topic's ideas (about 3K tokens).
-- * `activity` also says how many of each are left today.
-- * `collections.research_topic` (the student's topic text) is limited to 500 characters.
-- * `relevance` already exists (one verdict per paper, with the topic text it was checked against).
--   A student may now add and replace the verdicts of papers in their OWN collection with their own
--   token, as they do cards. Two new owner-only tables: `stated_gaps` (per paper, the authors' own
--   words) and `gap_ideas` (per topic, with a snapshot of the papers it was based on).

alter table public.usage_daily
  add column relevance_checks integer not null default 0 check (relevance_checks >= 0),
  add column gap_runs         integer not null default 0 check (gap_runs >= 0);

create or replace function private.daily_allowance(kind text, anonymous boolean)
returns integer
language sql
immutable
set search_path = ''
as $$
  select case
    when kind = 'question'   and anonymous     then 3   -- D8: a small live-question allowance
    when kind = 'question'   and not anonymous then 10  -- D24a
    when kind = 'gap_check'  and anonymous     then 0   -- demo visitors cannot run Gap Checks
    when kind = 'gap_check'  and not anonymous then 1   -- D24a; ~30K tokens each
    -- Four times the questions: one embedding per question, with room for retries.
    when kind = 'embedding'  and anonymous     then 10
    when kind = 'embedding'  and not anonymous then 40
    when kind = 'paper_card' and anonymous     then 0   -- D43: demo sessions make no cards
    when kind = 'paper_card' and not anonymous then 10  -- D43; ~6K tokens each
    when kind = 'relevance'  and anonymous     then 0   -- 3.2: demo sessions check nothing
    when kind = 'relevance'  and not anonymous then 10  -- one call of up to 4 papers, ~4K tokens
    when kind = 'gaps'       and anonymous     then 0   -- 3.3: demo sessions find no gaps
    when kind = 'gaps'       and not anonymous then 12  -- one paper's stated gaps or one topic's ideas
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
  carded    integer;
  relevant  integer;
  gapped    integer;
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
    select u.questions, u.gap_checks, u.paper_cards, u.relevance_checks, u.gap_runs
      into asked, checked, carded, relevant, gapped
      from public.usage_daily u where u.user_id = caller and u.day = today;
    return jsonb_build_object(
      'questions', private.allowance_summary(
        private.daily_allowance('question', anonymous), coalesce(asked, 0)),
      'gap_checks', private.allowance_summary(
        private.daily_allowance('gap_check', anonymous), coalesce(checked, 0)),
      'paper_cards', private.allowance_summary(
        private.daily_allowance('paper_card', anonymous), coalesce(carded, 0)),
      'relevance', private.allowance_summary(
        private.daily_allowance('relevance', anonymous), coalesce(relevant, 0)),
      'gaps', private.allowance_summary(
        private.daily_allowance('gaps', anonymous), coalesce(gapped, 0))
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

  select case kind
           when 'gap_check' then s.gap_check_weight
           when 'paper_card' then s.paper_card_weight
           else 1
         end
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
  elsif kind = 'gap_check' then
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
  elsif kind = 'paper_card' then
    with personal as (
      insert into public.usage_daily as u (user_id, day, paper_cards)
      values (caller, today, 1)
      on conflict (user_id, day) do update
        set paper_cards = u.paper_cards + 1
        where u.paper_cards < allowance
      returning u.paper_cards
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
    select (select paper_cards from personal), (select weighted from overall)
      into used, charged;
  elsif kind = 'relevance' then
    with personal as (
      insert into public.usage_daily as u (user_id, day, relevance_checks)
      values (caller, today, 1)
      on conflict (user_id, day) do update
        set relevance_checks = u.relevance_checks + 1
        where u.relevance_checks < allowance
      returning u.relevance_checks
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
    select (select relevance_checks from personal), (select weighted from overall)
      into used, charged;
  else  -- 'gaps': daily_allowance has already rejected every other kind
    with personal as (
      insert into public.usage_daily as u (user_id, day, gap_runs)
      values (caller, today, 1)
      on conflict (user_id, day) do update
        set gap_runs = u.gap_runs + 1
        where u.gap_runs < allowance
      returning u.gap_runs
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
    select (select gap_runs from personal), (select weighted from overall)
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


-- ── the topic text ──────────────────────────────────────────────────────────────────────────
alter table public.collections
  add constraint collections_research_topic_length
  check (research_topic is null or length(research_topic) <= 500);
-- The owner sets it (as the name, the only other column they may change).
grant update (research_topic) on public.collections to authenticated;
alter table public.relevance
  add constraint relevance_topic_length check (length(topic) <= 500),
  add constraint relevance_reason_length check (length(reason) <= 600);

-- ── who may write a verdict ─────────────────────────────────────────────────────────────────
create policy "relevance: owner adds" on public.relevance
  for insert to authenticated
  with check (private.owns_collection(private.paper_collection(paper_id)));

create policy "relevance: owner replaces" on public.relevance
  for update to authenticated
  using (private.owns_collection(private.paper_collection(paper_id)))
  with check (private.owns_collection(private.paper_collection(paper_id)));

-- ── stated gaps: what a paper's authors say, in their own words ─────────────────────────────
-- items: [{"quote": ..., "label": ..., "chunk": <chunk id>, "page_start": n}], at most 5. An
-- empty list is a result too ("No stated gaps in the passages LitLens read").
create table public.stated_gaps (
  id              uuid primary key default gen_random_uuid(),
  paper_id        uuid not null unique references public.papers (id) on delete cascade,
  items           jsonb not null default '[]'::jsonb
                  check (jsonb_typeof(items) = 'array' and jsonb_array_length(items) <= 5),
  model           text not null,
  prompt_version  text not null,
  created_at      timestamptz not null default now()
);
alter table public.stated_gaps enable row level security;
revoke all on public.stated_gaps from anon;
revoke truncate, references, trigger on public.stated_gaps from authenticated;

create policy "stated_gaps: readable with the collection" on public.stated_gaps
  for select to authenticated
  using (private.can_read_collection(private.paper_collection(paper_id)));
create policy "stated_gaps: owner adds" on public.stated_gaps
  for insert to authenticated
  with check (private.owns_collection(private.paper_collection(paper_id)));
create policy "stated_gaps: owner replaces" on public.stated_gaps
  for update to authenticated
  using (private.owns_collection(private.paper_collection(paper_id)))
  with check (private.owns_collection(private.paper_collection(paper_id)));

-- ── ideas suggested by LitLens, one set per topic ───────────────────────────────────────────
-- ideas: [{"idea", "why", "quotes": [{"paper_id", "quote", "chunk"}]}], at most 5. paper_ids is
-- the snapshot: every ready paper the topic held when the ideas were made, so that papers added
-- or removed later can be pointed out ("based on an earlier set of papers").
create table public.gap_ideas (
  id              uuid primary key default gen_random_uuid(),
  collection_id   uuid not null unique references public.collections (id) on delete cascade,
  ideas           jsonb not null default '[]'::jsonb
                  check (jsonb_typeof(ideas) = 'array' and jsonb_array_length(ideas) <= 5),
  paper_ids       uuid[] not null default '{}',
  model           text not null,
  prompt_version  text not null,
  created_at      timestamptz not null default now()
);
alter table public.gap_ideas enable row level security;
revoke all on public.gap_ideas from anon;
revoke truncate, references, trigger on public.gap_ideas from authenticated;

create policy "gap_ideas: readable with the collection" on public.gap_ideas
  for select to authenticated
  using (private.can_read_collection(collection_id));
create policy "gap_ideas: owner adds" on public.gap_ideas
  for insert to authenticated
  with check (private.owns_collection(collection_id));
create policy "gap_ideas: owner replaces" on public.gap_ideas
  for update to authenticated
  using (private.owns_collection(collection_id))
  with check (private.owns_collection(collection_id));
