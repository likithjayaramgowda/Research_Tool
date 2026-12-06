-- The chunks policy (ADR 0020 section 5) shows exactly the rows the old rule showed.
--
-- OLD RULE (written out here so the proof does not depend on the policy it replaces):
--   private.can_read_collection(private.paper_collection(paper_id))
-- NEW POLICY: whatever `select ... from public.chunks` returns to the `authenticated` role.
--
-- For each caller the old rule is evaluated by the table owner (who is not subject to row-level
-- security) over EVERY chunk, with that caller's token claims set. The new policy is then read
-- as that caller through the real `authenticated` role. The two lists of chunk ids must be equal,
-- and not trivially so: every list is checked to hold what we expect. Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(16);

insert into auth.users (id, is_anonymous) values
  ('c0000000-0000-0000-0000-000000000001', false),
  ('c0000000-0000-0000-0000-000000000002', false),
  ('c0000000-0000-0000-0000-000000000003', false);   -- a signed-in student with no library
insert into public.collections (id, owner_id, name) values
  ('cc000000-0000-0000-0000-000000000001', 'c0000000-0000-0000-0000-000000000001', 'One'),
  ('cc000000-0000-0000-0000-000000000002', 'c0000000-0000-0000-0000-000000000002', 'Two');
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status) values
  ('c1000000-0000-0000-0000-000000000001', 'cc000000-0000-0000-0000-000000000001', 'c/1.pdf', '1.pdf', 1, 'ready'),
  ('c1000000-0000-0000-0000-000000000002', 'cc000000-0000-0000-0000-000000000001', 'c/2.pdf', '2.pdf', 1, 'reading'),
  ('c1000000-0000-0000-0000-000000000003', 'cc000000-0000-0000-0000-000000000002', 'c/3.pdf', '3.pdf', 1, 'ready'),
  ('c1000000-0000-0000-0000-0000000000dd', '00000000-0000-0000-0000-0000000000de', 'demo/c.pdf', 'd.pdf', 1, 'ready');
insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version, is_reference) values
  ('c2000000-0000-0000-0000-000000000001', 'c1000000-0000-0000-0000-000000000001', 0, 1, 1, 'a', 'test', false),
  ('c2000000-0000-0000-0000-000000000002', 'c1000000-0000-0000-0000-000000000001', 1, 1, 1, 'b', 'test', true),
  ('c2000000-0000-0000-0000-000000000003', 'c1000000-0000-0000-0000-000000000002', 0, 1, 1, 'c', 'test', false),
  ('c2000000-0000-0000-0000-000000000004', 'c1000000-0000-0000-0000-000000000003', 0, 1, 1, 'd', 'test', false),
  ('c2000000-0000-0000-0000-000000000005', 'c1000000-0000-0000-0000-0000000000dd', 0, 1, 1, 'e', 'test', false);

create temp table seen (caller text, kind text, ids text[]);
grant all on seen to public;

-- Records what a caller sees under the old rule (as the table owner, over every chunk) and under
-- the new policy (as `authenticated`).
create function pg_temp.measure(caller text, uid text, anonymous boolean) returns void
language plpgsql as $$
begin
  perform set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true);
  insert into seen
    select caller, 'old', coalesce(array_agg(id::text order by id), '{}')
      from public.chunks where private.can_read_collection(private.paper_collection(paper_id));
  set local role authenticated;
  insert into seen
    select caller, 'new', coalesce(array_agg(id::text order by id), '{}') from public.chunks;
  reset role;
end $$;

select pg_temp.measure('owner', 'c0000000-0000-0000-0000-000000000001', false);
select pg_temp.measure('other student', 'c0000000-0000-0000-0000-000000000002', false);
-- An anonymous session carrying the OWNER's user id: it must see no more than a demo visitor.
select pg_temp.measure('anonymous', 'c0000000-0000-0000-0000-000000000001', true);
select pg_temp.measure('stranger', 'c0000000-0000-0000-0000-000000000003', false);

create function pg_temp.ids(caller text, k text) returns text[] language sql as $$
  select array(select x from seen s, unnest(s.ids) x
                where s.caller = $1 and s.kind = $2 and x like 'c2000000-%' order by x)
$$;
create function pg_temp.whole(caller text, k text) returns text[] language sql as $$
  select ids from seen where seen.caller = $1 and seen.kind = $2
$$;

-- The same set, over every chunk in the database (the seed's included), for each caller.
select is(pg_temp.whole('owner', 'new'), pg_temp.whole('owner', 'old'), 'owner: same chunks, new policy and old rule');
select is(pg_temp.whole('other student', 'new'), pg_temp.whole('other student', 'old'), 'other student: same chunks');
select is(pg_temp.whole('anonymous', 'new'), pg_temp.whole('anonymous', 'old'), 'anonymous session: same chunks');
select is(pg_temp.whole('stranger', 'new'), pg_temp.whole('stranger', 'old'), 'student with no library: same chunks');

-- And the sets are what they should be, so "equal" is not "equally empty".
select is(pg_temp.ids('owner', 'new'),
  array['c2000000-0000-0000-0000-000000000001','c2000000-0000-0000-0000-000000000002',
        'c2000000-0000-0000-0000-000000000003','c2000000-0000-0000-0000-000000000005'],
  'owner sees all of their own chunks (reading paper and references too) and the demo''s');
select is(pg_temp.ids('other student', 'new'),
  array['c2000000-0000-0000-0000-000000000004','c2000000-0000-0000-0000-000000000005'],
  'another student sees their own and the demo''s, none of the owner''s');
select is(pg_temp.ids('anonymous', 'new'), array['c2000000-0000-0000-0000-000000000005'],
  'an anonymous session sees only the demo, even with the owner''s user id');
select is(pg_temp.ids('stranger', 'new'), array['c2000000-0000-0000-0000-000000000005'],
  'a student with no library sees only the demo');
select ok(cardinality(pg_temp.whole('owner', 'new')) > 4, 'the whole-database comparison is not trivially empty');
select is(pg_temp.ids('owner', 'old'), pg_temp.ids('owner', 'new'), 'owner: the fixtures agree too');
select is(pg_temp.ids('other student', 'old'), pg_temp.ids('other student', 'new'), 'other student: fixtures agree');
select is(pg_temp.ids('anonymous', 'old'), pg_temp.ids('anonymous', 'new'), 'anonymous: fixtures agree');

-- Nobody without a session, and nobody on the anon role, reads chunks at all.
set local role anon;
select throws_ok('select count(*) from public.chunks', '42501', null, 'the anon role cannot read chunks');
reset role;
select set_config('request.jwt.claims', '', true);
set local role authenticated;
select is((select array_agg(id::text order by id) from public.chunks where id::text like 'c2000000-%'),
  array['c2000000-0000-0000-0000-000000000005'],
  'authenticated with no user at all sees only the demo, as under the old rule');
reset role;

-- The shape: one select policy, for authenticated, no function calls in it, and no extra
-- security definer function (hybrid_search.test.sql's guard counts them).
select is(
  (select array_agg(format('%s|%s|%s', policyname, cmd, array_to_string(roles, ','))) from pg_policies
    where schemaname = 'public' and tablename = 'chunks'),
  array['chunks: readable with the collection|SELECT|authenticated'],
  'chunks has exactly one policy, select-only, for authenticated');
select ok(
  (select qual from pg_policies where schemaname = 'public' and tablename = 'chunks') not like '%can_read_collection%',
  'the policy no longer calls the per-row functions');
select * from finish();
rollback;
