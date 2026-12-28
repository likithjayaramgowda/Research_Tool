-- Paper cards against the global ceiling (D43), run with `supabase test db` (pgTAP).
-- A card weighs 2; a refused one charges nothing, personally or globally; the activity answer
-- says how many cards are left. Same method as usage_quota.test.sql: users made inside one
-- transaction, acted as by setting the JWT claims, everything rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(10);

update private.quota_settings set daily_ceiling = 5, gap_check_weight = 6, paper_card_weight = 2;
delete from private.usage_global;

insert into auth.users (id, is_anonymous)
values ('00000000-0000-0000-0000-2000000000a1', false),
       ('00000000-0000-0000-0000-2000000000a2', false),
       ('00000000-0000-0000-0000-2000000000a3', true);

create function pg_temp.act_as(who uuid, anonymous boolean default false) returns void
language sql as $$
  select set_config('request.jwt.claims', json_build_object(
    'sub', who, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true)
$$;
create function pg_temp.global() returns integer language sql as $$
  select coalesce((select weighted from private.usage_global), 0)
$$;
create function pg_temp.cards(who uuid) returns integer language sql as $$
  select coalesce((select paper_cards from public.usage_daily where user_id = who), 0)
$$;

select pg_temp.act_as('00000000-0000-0000-0000-2000000000a1');
select is(public.record_usage('paper_card')::integer, 9, 'a card is charged and nine are left');
select is(pg_temp.global(), 2, 'a card moves the global counter by 2 (paper_card_weight)');
select is(public.record_usage('paper_card')::integer, 8, 'a second card is charged');
select is(pg_temp.global(), 4, 'so the counter reads 4');

-- Five is the ceiling and a card weighs 2: a third would make 6.
select throws_like(
  $$select public.record_usage('paper_card')$$, '%"ceiling_reached"%',
  'a card that would pass the ceiling is refused with ceiling_reached'
);
select is(
  array[pg_temp.global(), pg_temp.cards('00000000-0000-0000-0000-2000000000a1')], array[4, 2],
  'and charged nothing, globally or personally'
);
select is(public.record_usage('question')::integer, 9, 'a question (weight 1) still fits');

-- The activity answer carries the card allowance.
select is(
  public.record_usage('activity') -> 'paper_cards',
  '{"allowance": 10, "used": 2, "remaining": 8}'::jsonb,
  'activity says 8 of 10 cards are left'
);

-- A demo session has none.
select pg_temp.act_as('00000000-0000-0000-0000-2000000000a3', true);
select throws_like(
  $$select public.record_usage('paper_card')$$, '%"allowance_spent"%',
  'a demo session is refused with allowance_spent'
);
select is(
  public.record_usage('activity') -> 'paper_cards',
  '{"allowance": 0, "used": 0, "remaining": 0}'::jsonb,
  'and its activity answer says 0 cards'
);

select * from finish();
rollback;
