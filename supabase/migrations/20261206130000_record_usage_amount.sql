-- Slice 2.2: record_usage learns "how much" (token accounting, open item 5) and one new metered
-- kind, 'embedding' (so the embed Edge Function can serve a session's own questions without
-- becoming a free embedding service).
--
--   record_usage(kind text, amount integer default 1)
--
-- Still the ONE security definer function (D22): it is the old function with a second argument,
-- so the old (text) version is dropped in the same transaction. Old callers that pass only the
-- kind keep working, because `amount` defaults to 1.
--
-- New kinds:
--   input_tokens, output_tokens  add `amount` (1..50000) to the caller's day. Recorded, not
--                                metered: allowances stay in questions for now.
--   embedding                    one embedded question, metered per caller (40 a day signed in,
--                                10 anonymous), checked and counted in one statement. No global
--                                counter and no effect on the ceiling.
--
-- Additive for D32: nothing the old code calls changes meaning.

alter table public.usage_daily
  add column embeddings integer not null default 0 check (embeddings >= 0);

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
  end;
$$;

drop function public.record_usage(text);

create function public.record_usage(kind text, amount integer default 1)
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

comment on function public.record_usage(text, integer) is
  'D22/D24/D25: question or gap_check charges auth.uid() and the global ceiling and returns the '
  'remaining allowance as a number (429 allowance_spent or ceiling_reached when refused); '
  'activity stamps last_active_at and returns {questions, gap_checks} with allowance, used and '
  'remaining; embedding is metered per caller; input_tokens and output_tokens add amount (1 to '
  '50000) to the caller''s day and return the new total.';

revoke execute on function public.record_usage(text, integer) from public, anon;
grant execute on function public.record_usage(text, integer) to authenticated;
