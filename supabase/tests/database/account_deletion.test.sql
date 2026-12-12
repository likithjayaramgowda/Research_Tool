-- Slice 4.4: who can ask for an account to be deleted, and who can see the requests.
begin;
create extension if not exists pgtap with schema extensions;
select plan(12);

insert into auth.users (id, email, is_anonymous)
values ('00000000-0000-0000-0000-00000000a441', 'del-a@litlens.test', false),
       ('00000000-0000-0000-0000-00000000b441', 'del-b@litlens.test', false),
       ('00000000-0000-0000-0000-00000000c441', null, true);

create function pg_temp.as_session(uid uuid, anonymous boolean) returns void
language sql as $$
  select set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true),
    set_config('role', 'authenticated', true);
$$;

select ok(
  not has_function_privilege('anon', 'public.request_account_deletion()', 'execute')
  and has_function_privilege('authenticated', 'public.request_account_deletion()', 'execute'),
  'asking needs a session'
);
select ok(
  not has_function_privilege('authenticated', 'public.pending_account_deletions()', 'execute')
  and not has_function_privilege('anon', 'public.pending_account_deletions()', 'execute')
  and has_function_privilege('service_role', 'public.pending_account_deletions()', 'execute'),
  'only the worker lists the requests'
);
select ok(
  not has_table_privilege('authenticated', 'private.account_deletions', 'select')
  and not has_table_privilege('authenticated', 'private.account_deletions', 'insert')
  and not has_table_privilege('authenticated', 'private.account_deletions', 'delete'),
  'no session can read, write or withdraw a request directly'
);
select is(
  (select pronargs::int from pg_proc where oid = 'public.request_account_deletion()'::regprocedure),
  0, 'the request names no account: it can only be the caller''s'
);

select pg_temp.as_session('00000000-0000-0000-0000-00000000c441', true);
select throws_ok(
  'select public.request_account_deletion()', '42501',
  'only a signed-in account can be deleted', 'a demo session is refused'
);

select pg_temp.as_session('00000000-0000-0000-0000-00000000a441', false);
select lives_ok('select public.request_account_deletion()', 'a student may ask');
select lives_ok('select public.request_account_deletion()', 'and asking twice is harmless');
select throws_ok('select public.pending_account_deletions()', '42501', null,
  'a student cannot list who is leaving');

reset role;
select is(
  (select array_agg(user_id::text) from private.account_deletions
    where user_id::text like '%441'),
  array['00000000-0000-0000-0000-00000000a441'],
  'one request, for the caller only'
);

set local role service_role;
select ok(
  '00000000-0000-0000-0000-00000000a441' in (select public.pending_account_deletions()),
  'the worker sees it'
);
reset role;

delete from auth.users where id = '00000000-0000-0000-0000-00000000a441';
select is(
  (select count(*)::int from private.account_deletions
    where user_id = '00000000-0000-0000-0000-00000000a441'),
  0, 'the request goes with the account'
);
select is(
  (select count(*)::int from public.profiles where id = '00000000-0000-0000-0000-00000000b441'),
  1, 'the other account is untouched'
);

select * from finish();
rollback;
