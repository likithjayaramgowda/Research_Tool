-- The papers policy (D31), exercised inside the database with pgTAP.
--
-- The HTTP tests in supabase/tests/isolation prove the rules through PostgREST with real JWTs,
-- where two other layers also protect papers: RLS on `collections` (each rule's `exists` reads
-- it as the caller) and the restrictive insert guard. Either layer can hide a hole in the
-- hand-written rules, so here both are taken away, inside this rolled-back transaction, and the
-- rules are tested on their own. That includes an anonymous token whose user id OWNS a
-- collection (the API cannot create one, because an anonymous session has no profile), which
-- shows the rules go through signed_in_uid() and not plain auth.uid().
begin;
create extension if not exists pgtap with schema extensions;
select plan(17);

-- Two users with a collection each. `e` will present an anonymous token.
insert into auth.users (id, is_anonymous) values
  ('e0000000-0000-0000-0000-000000000001', false),
  ('e0000000-0000-0000-0000-000000000002', false);
insert into public.collections (id, owner_id, name) values
  ('ec000000-0000-0000-0000-000000000001', 'e0000000-0000-0000-0000-000000000001', 'E'),
  ('ec000000-0000-0000-0000-000000000002', 'e0000000-0000-0000-0000-000000000002', 'F');
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes) values
  ('e1000000-0000-0000-0000-000000000001', 'ec000000-0000-0000-0000-000000000001', 'e/1.pdf', '1.pdf', 1),
  ('e1000000-0000-0000-0000-000000000002', 'ec000000-0000-0000-0000-000000000002', 'e/2.pdf', '2.pdf', 1),
  ('e1000000-0000-0000-0000-0000000000dd', '00000000-0000-0000-0000-0000000000de', 'demo/pg.pdf', 'd.pdf', 1);

-- For this transaction only: no insert guard, and every collection visible to every session.
drop policy "papers: new rows start empty" on public.papers;
create policy "pgtap: every collection is visible" on public.collections
  for select to authenticated using (true);

create function pg_temp.sign_in(uid text, anonymous boolean) returns void language sql as $$
  select set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true);
$$;
-- How many rows of these three the caller sees.
create function pg_temp.seen() returns text language sql as $$
  select coalesce(string_agg(original_filename, ',' order by original_filename), '')
    from public.papers where id::text like 'e1000000-%';
$$;
create function pg_temp.add(collection text) returns text language sql as $$
  select format('insert into public.papers (collection_id, storage_path, original_filename, file_size_bytes) values (%L, %L, ''n.pdf'', 1)',
                collection, 'pg/' || gen_random_uuid());
$$;
create function pg_temp.changed(paper text) returns integer language plpgsql as $$
declare n integer;
begin
  update public.papers set title = 'changed' where id = paper::uuid;
  get diagnostics n = row_count;
  return n;
end $$;
create function pg_temp.removed(paper text) returns integer language plpgsql as $$
declare n integer;
begin
  delete from public.papers where id = paper::uuid;
  get diagnostics n = row_count;
  return n;
end $$;

set local role authenticated;

-- The owner.
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000001', false);
select is(pg_temp.seen(), '1.pdf,d.pdf', 'a user sees their own paper and the demo, not another user''s');
select throws_ok(pg_temp.add('ec000000-0000-0000-0000-000000000002'), '42501', null,
  'a user cannot add to another user''s collection');
select throws_ok(pg_temp.add('00000000-0000-0000-0000-0000000000de'), '42501', null,
  'a user cannot add to the demo');
select is(pg_temp.changed('e1000000-0000-0000-0000-000000000002'), 0, 'cannot change another''s paper');
select is(pg_temp.changed('e1000000-0000-0000-0000-0000000000dd'), 0, 'cannot change a demo paper');
select is(pg_temp.removed('e1000000-0000-0000-0000-000000000002'), 0, 'cannot delete another''s paper');
select is(pg_temp.removed('e1000000-0000-0000-0000-0000000000dd'), 0, 'cannot delete a demo paper');
select is(pg_temp.changed('e1000000-0000-0000-0000-000000000001'), 1, 'can change own title');
select lives_ok(pg_temp.add('ec000000-0000-0000-0000-000000000001'), 'can add to own collection');

-- The same user id on an ANONYMOUS token: it owns the collection on paper, and still gets
-- nothing but the demo, read-only.
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000001', true);
select is(pg_temp.seen(), 'd.pdf', 'an anonymous token sees only the demo, even for a collection its id owns');
select throws_ok(pg_temp.add('ec000000-0000-0000-0000-000000000001'), '42501', null,
  'an anonymous token cannot add, even to a collection its id owns');
select throws_ok(pg_temp.add('00000000-0000-0000-0000-0000000000de'), '42501', null,
  'an anonymous token cannot add to the demo');
select is(pg_temp.changed('e1000000-0000-0000-0000-000000000001'), 0, 'anonymous cannot change');
select is(pg_temp.changed('e1000000-0000-0000-0000-0000000000dd'), 0, 'anonymous cannot change the demo');
select is(
  pg_temp.removed('e1000000-0000-0000-0000-000000000001')
    + pg_temp.removed('e1000000-0000-0000-0000-0000000000dd'),
  0, 'anonymous cannot delete');

-- And the owner can delete their own.
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000001', false);
select is(pg_temp.removed('e1000000-0000-0000-0000-000000000001'), 1, 'a user can delete their own paper');

-- The UPDATE rule's WITH CHECK. The column grant stops anyone naming collection_id today, so
-- widen it for this transaction to see the rule refuse the move by itself.
reset role;
grant update (collection_id) on public.papers to authenticated;
set local role authenticated;
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000002', false);
select throws_ok(
  $$ update public.papers set collection_id = '00000000-0000-0000-0000-0000000000de'
      where id = 'e1000000-0000-0000-0000-000000000002' $$,
  '42501', null, 'a paper cannot be moved into the demo, even if the column were granted');

reset role;
select * from finish();
rollback;
