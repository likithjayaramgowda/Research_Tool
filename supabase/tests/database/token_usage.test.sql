-- Slice 2.2: record_usage(kind, amount): token accounting and the metered 'embedding' kind.
-- Inside one rolled-back transaction, acting as users by setting the JWT claims auth.uid() and
-- auth.jwt() read (the same technique as usage_quota.test.sql).
begin;
create extension if not exists pgtap with schema extensions;
select plan(23);

update private.quota_settings set daily_ceiling = 100, gap_check_weight = 6;
delete from private.usage_global;

insert into auth.users (id, is_anonymous) values
  ('00000000-0000-0000-0000-2000000000a1', false),
  ('00000000-0000-0000-0000-2000000000b2', false),
  ('00000000-0000-0000-0000-2000000000c3', true);

create function pg_temp.act_as(who text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object(
    'sub', ('00000000-0000-0000-0000-2000000000' || who)::uuid, 'role', 'authenticated',
    'is_anonymous', who = 'c3')::text, true)
$$;
create function pg_temp.row_of(who text, out i integer, out o integer, out e integer, out q integer)
language sql as $$
  select coalesce(input_tokens, 0), coalesce(output_tokens, 0), coalesce(embeddings, 0),
         coalesce(questions, 0)
    from (select 1) one
    left join public.usage_daily u
      on u.user_id = ('00000000-0000-0000-0000-2000000000' || who)::uuid and u.day = current_date
$$;

-- ── tokens are added to the caller's own day ───────────────────────────────────────────────
select pg_temp.act_as('a1');
select is(public.record_usage('input_tokens', 1200), '1200'::jsonb, 'first input tokens return the total');
select is(public.record_usage('input_tokens', 300), '1500'::jsonb, 'input tokens add up');
select is(public.record_usage('output_tokens', 80), '80'::jsonb, 'output tokens are counted separately');
select is(
  (select (pg_temp.row_of('a1')).i * 1000 + (pg_temp.row_of('a1')).o), 1500080,
  'the row holds 1500 input and 80 output tokens'
);
select is((pg_temp.row_of('a1')).q, 0, 'recording tokens does not count a question');
select is(
  (select coalesce(sum(weighted), 0)::integer from private.usage_global), 0,
  'recording tokens does not touch the global ceiling counter'
);

-- ── only the caller's own row moves ────────────────────────────────────────────────────────
select is((pg_temp.row_of('b2')).i, 0, 'another user''s tokens are untouched');
select pg_temp.act_as('c3');
select is(public.record_usage('input_tokens', 50), '50'::jsonb, 'anonymous sessions are metered the same way (D21)');

-- ── the amount is bounded ──────────────────────────────────────────────────────────────────
select pg_temp.act_as('a1');
select throws_ok($$select public.record_usage('input_tokens', 0)$$, '22023', null, 'zero tokens refused');
select throws_ok($$select public.record_usage('input_tokens', -5)$$, '22023', null, 'negative tokens refused');
select throws_ok($$select public.record_usage('output_tokens', 50001)$$, '22023', null, 'more than 50000 in one call refused');
select throws_ok($$select public.record_usage('input_tokens', null)$$, '22023', null, 'a missing amount refused');
select lives_ok($$select public.record_usage('output_tokens', 50000)$$, 'exactly 50000 is accepted');
select is((pg_temp.row_of('a1')).o, 50080, 'refused calls added nothing');

-- ── counted one at a time ──────────────────────────────────────────────────────────────────
select throws_ok($$select public.record_usage('question', 5)$$, '22023', null, 'a question cannot be charged in bulk');
select throws_ok($$select public.record_usage('embedding', 2)$$, '22023', null, 'an embedding cannot be charged in bulk');
select is((pg_temp.row_of('a1')).q, 0, 'the refused bulk question charged nothing');
select is(public.record_usage('question'), '9'::jsonb, 'the old one-argument call still works');

-- ── embeddings: 40 a day signed in, 10 anonymous, one statement ────────────────────────────
select is(
  (select max(public.record_usage('embedding')::integer) from generate_series(1, 40)), 39,
  'forty embeddings fit in the signed-in allowance'
);
select throws_like($$select public.record_usage('embedding')$$, '%"allowance_spent"%', 'the forty-first is refused');
select is((pg_temp.row_of('a1')).e, 40, 'the refused embedding charged nothing');
select pg_temp.act_as('c3');
select is(
  (select count(*)::integer from (select public.record_usage('embedding') from generate_series(1, 10)) s),
  10, 'an anonymous session may embed ten times'
);
select throws_like($$select public.record_usage('embedding')$$, '%"allowance_spent"%', 'and not an eleventh');

select * from finish();
rollback;
