-- Slice 3.1: paper cards (D43).
--
-- * `paper_card` is a new kind for record_usage: 10 a day signed in, none for demo sessions,
--   weight 2 against the global ceiling (a card is about 6K tokens against a question's 5K, and a
--   remade card costs another one). Charged in one statement with the global counter, like
--   questions and Gap Checks, so two simultaneous requests cannot both take the last one.
-- * The `activity` answer also says how many cards are left today, so the UI keeps no copy.
-- * A student may add and replace the cards of papers in their OWN collection, with their own
--   token, as they add messages. Nobody can write a demo paper's card (the demo has no owner) and
--   a demo session owns no collection, so neither can reach these policies. Reading is unchanged.

alter table public.usage_daily
  add column paper_cards integer not null default 0 check (paper_cards >= 0);

-- Fields the model wrote something for but no sentence could be confirmed (a check took it out).
-- The page says "Left out: LitLens could not confirm it", not "Not found", for these: the paper
-- is not necessarily silent. A field the model left empty is not listed.
alter table public.paper_cards
  add column left_out text[] not null default '{}'
  check (left_out <@ array['question', 'method', 'data', 'findings', 'limitations']);

-- Who checked the card besides the model that wrote it (ADR 0029, addendum):
--   'none'   no second check ran (a student's card when the checking model was busy, out of
--            quota or gave no verdict for some sentence): the page says "Not double-checked";
--   'model'  a second model read every sentence against its passages; the ones it doubted carry
--            a note inside `citations` ("Check this one", never removed);
--   'person' the owner read every sentence (the demo cards): "Written by AI, checked by a person".
-- A student can set this on their own private card, as they can set any other column of it; the
-- label is only ever shown to the card's own owner or, for demo cards, to everyone, and nobody but
-- the owner can write a demo paper's card.
alter table public.paper_cards
  add column checked text not null default 'none'
  check (checked in ('none', 'model', 'person'));

-- A card costs two questions of the day's ceiling. Measured 2026-12-30 (night run, real calls):
-- the writer used 4.5K to 6.3K tokens a card (average 5.3K), the second check about 3K on a
-- different model with its own 200K a day, so about 8.3K a card against about 5K a question: 1.7
-- questions, rounded up to 2. The check is on qwen, the last model the answers fall back to, so a
-- day of nothing but cards (50 under a ceiling of 100) could spend its 200K; the card is then
-- saved "Not double-checked" and the fallback is what is lost, not the card.
alter table private.quota_settings
  add column paper_card_weight integer not null default 2 check (paper_card_weight >= 1);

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
    select u.questions, u.gap_checks, u.paper_cards into asked, checked, carded
      from public.usage_daily u where u.user_id = caller and u.day = today;
    return jsonb_build_object(
      'questions', private.allowance_summary(
        private.daily_allowance('question', anonymous), coalesce(asked, 0)),
      'gap_checks', private.allowance_summary(
        private.daily_allowance('gap_check', anonymous), coalesce(checked, 0)),
      'paper_cards', private.allowance_summary(
        private.daily_allowance('paper_card', anonymous), coalesce(carded, 0))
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
  else  -- 'paper_card': daily_allowance has already rejected every other kind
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


-- ── who may write a card ────────────────────────────────────────────────────────────────────
-- One card per paper (paper_id is unique); the API replaces it by inserting with a merge.
create policy "paper_cards: owner adds" on public.paper_cards
  for insert to authenticated
  with check (private.owns_collection(private.paper_collection(paper_id)));

create policy "paper_cards: owner replaces" on public.paper_cards
  for update to authenticated
  using (private.owns_collection(private.paper_collection(paper_id)))
  with check (private.owns_collection(private.paper_collection(paper_id)));
