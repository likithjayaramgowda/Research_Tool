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
select plan(23);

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
-- The demo, in full: what the anonymous session and the student with no library see over the WHOLE
-- database is every demo chunk and nothing else, and there is at least one (slice 2.6 relies on it).
create temp view demo_chunks as
  select coalesce(array_agg(ch.id::text order by ch.id), '{}') as ids
    from public.chunks ch join public.papers p on p.id = ch.paper_id
   where p.collection_id = '00000000-0000-0000-0000-0000000000de';
select ok((select cardinality(ids) > 0 from demo_chunks), 'the demo collection has chunks to see');
select is(pg_temp.whole('anonymous', 'new'), (select ids from demo_chunks),
  'an anonymous session sees exactly the demo chunks');
select is(pg_temp.whole('stranger', 'new'), (select ids from demo_chunks),
  'a student with no library sees exactly the demo chunks');

-- Layers. The collections policy also hides other people's rows, so a hole in the papers policy
-- could hide behind it. Relax it (inside this transaction only): papers and chunks must still keep
-- the owner's rows from another student, and from an anonymous session carrying the owner's id.
drop policy "collections: owner or published demo reads" on public.collections;
create policy "collections: owner or published demo reads" on public.collections
  for select to authenticated using (true);

create function pg_temp.sees(uid text, anonymous boolean) returns text[] language plpgsql as $$
declare found text[];
begin
  perform set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true);
  set local role authenticated;
  select array(
    select 'paper ' || right(id::text, 2) from public.papers where id::text like 'c1000000-%'
    union all
    select 'chunk ' || right(id::text, 2) from public.chunks where id::text like 'c2000000-%'
    order by 1) into found;
  reset role;
  return found;
end $$;

select is(pg_temp.sees('c0000000-0000-0000-0000-000000000002', false),
  array['chunk 04', 'chunk 05', 'paper 03', 'paper dd'],
  'collections relaxed: another student still sees only their own and the demo');
select is(pg_temp.sees('c0000000-0000-0000-0000-000000000001', true),
  array['chunk 05', 'paper dd'],
  'collections relaxed: an anonymous session with the owner''s id still sees only the demo');
select is(pg_temp.sees('c0000000-0000-0000-0000-000000000001', false),
  array['chunk 01', 'chunk 02', 'chunk 03', 'chunk 05', 'paper 01', 'paper 02', 'paper dd'],
  'collections relaxed: the owner still sees their own, so the check is not blind');
select is((select count(*)::int from pg_policies where schemaname = 'public'
            and tablename = 'collections' and cmd = 'SELECT' and qual = 'true'), 1,
  'the relaxation really was in place while those three ran');
select * from finish();
rollback;
