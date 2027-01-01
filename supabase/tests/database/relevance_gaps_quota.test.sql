-- Relevance and research gaps against the global ceiling (slices 3.2, 3.3), run with
-- `supabase test db` (pgTAP). Each weighs 1; a refused one charges nothing, personally or
-- globally; the activity answer says how many are left; a demo session has none of either.
-- Same method as paper_card_quota.test.sql: users made inside one transaction, acted as by
-- setting the JWT claims, everything rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(12);

update private.quota_settings set daily_ceiling = 3, gap_check_weight = 6, paper_card_weight = 2;
delete from private.usage_global;

insert into auth.users (id, is_anonymous)
values ('00000000-0000-0000-0000-3000000000a1', false),
       ('00000000-0000-0000-0000-3000000000a3', true);

create function pg_temp.act_as(who uuid, anonymous boolean default false) returns void
language sql as $$
  select set_config('request.jwt.claims', json_build_object(
    'sub', who, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true)
$$;
create function pg_temp.global() returns integer language sql as $$
  select coalesce((select weighted from private.usage_global), 0)
$$;
create function pg_temp.used(who uuid, col text) returns integer language plpgsql as $$
declare n integer;
begin
  execute format('select coalesce((select %I from public.usage_daily where user_id = $1), 0)', col)
    into n using who;
  return n;
end $$;

select pg_temp.act_as('00000000-0000-0000-0000-3000000000a1');
select is(public.record_usage('relevance')::integer, 9, 'a relevance check is charged and nine are left');
select is(pg_temp.global(), 1, 'it moves the global counter by 1');
select is(public.record_usage('gaps')::integer, 11, 'a gaps request is charged and eleven are left');
select is(pg_temp.global(), 2, 'it moves the global counter by 1 too');
select is(public.record_usage('gaps')::integer, 10, 'a second one is charged');

-- The ceiling is 3 and it now reads 3: a fourth of either would make 4.
select throws_like(
  $$select public.record_usage('relevance')$$, '%"ceiling_reached"%',
  'a relevance check past the ceiling is refused with ceiling_reached'
);
select throws_like(
  $$select public.record_usage('gaps')$$, '%"ceiling_reached"%',
  'and so is a gaps request'
);
select is(
  array[pg_temp.global(), pg_temp.used('00000000-0000-0000-0000-3000000000a1', 'relevance_checks'),
        pg_temp.used('00000000-0000-0000-0000-3000000000a1', 'gap_runs')],
  array[3, 1, 2],
  'and neither charged anything, globally or personally'
);
select is(
  public.record_usage('activity') -> 'relevance',
  '{"allowance": 10, "used": 1, "remaining": 9}'::jsonb,
  'activity says 9 of 10 relevance checks are left'
);
select is(
  public.record_usage('activity') -> 'gaps',
  '{"allowance": 12, "used": 2, "remaining": 10}'::jsonb,
  'and 10 of 12 gaps requests'
);

-- A demo session has none of either.
select pg_temp.act_as('00000000-0000-0000-0000-3000000000a3', true);
select throws_like(
  $$select public.record_usage('relevance')$$, '%"allowance_spent"%',
  'a demo session is refused a relevance check with allowance_spent'
);
select throws_like(
  $$select public.record_usage('gaps')$$, '%"allowance_spent"%',
  'and a gaps request'
);

select * from finish();
rollback;
