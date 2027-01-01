-- Topics (D40): what a student may do with one, the limit of 10, and demo topics.
--
-- The HTTP tests in supabase/tests/isolation/test_topics.py go through PostgREST with real
-- tokens. Here the SELECT rule is taken away for the write tests, so that a hole in a write rule
-- cannot hide behind it, and an anonymous token is given an id that OWNS a topic, so the rules
-- are shown to go through signed_in_uid() and not plain auth.uid().
begin;
create extension if not exists pgtap with schema extensions;
select plan(40);

insert into auth.users (id, is_anonymous) values
  ('e0000000-0000-0000-0000-000000000001', false),
  ('e0000000-0000-0000-0000-000000000002', false);
insert into public.collections (id, owner_id, name) values
  ('ec000000-0000-0000-0000-000000000001', 'e0000000-0000-0000-0000-000000000001', 'Mine'),
  ('ec000000-0000-0000-0000-000000000002', 'e0000000-0000-0000-0000-000000000002', 'Theirs'),
  -- Only the last two tests touch this one, so no earlier test can have changed it first.
  ('ec000000-0000-0000-0000-000000000003', 'e0000000-0000-0000-0000-000000000002', 'Also theirs');

create function pg_temp.sign_in(uid text, anonymous boolean) returns void language sql as $$
  select set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', anonymous)::text, true);
$$;
create function pg_temp.create_topic(owner text, name text) returns text language sql as $$
  select format('insert into public.collections (owner_id, name) values (%L, %L)', owner, name);
$$;
create function pg_temp.renamed(topic text) returns integer language plpgsql as $$
declare n integer;
begin
  update public.collections set name = 'changed' where id = topic::uuid;
  get diagnostics n = row_count;
  return n;
end $$;
create function pg_temp.removed(topic text) returns integer language plpgsql as $$
declare n integer;
begin
  delete from public.collections where id = topic::uuid;
  get diagnostics n = row_count;
  return n;
end $$;

-- ── the demo ────────────────────────────────────────────────────────────────────────────────
select results_eq(
  $$ select name, slug, position::int, published from public.collections
      where id = '00000000-0000-0000-0000-0000000000de' $$,
  $$ values ('RAG and LLM evaluation', 'rag', 1, true) $$,
  'the first demo collection is the published RAG topic, with the same id');
select lives_ok(
  $$ insert into public.collections (id, owner_id, is_demo, name, slug, position)
     values ('ed000000-0000-0000-0000-000000000001', null, true, 'Second', 'second', 2) $$,
  'there can be a second demo topic');
select is(
  (select published from public.collections where id = 'ed000000-0000-0000-0000-000000000001'),
  false, 'a new demo topic is not published');
select throws_ok(
  $$ insert into public.collections (owner_id, is_demo, name, slug)
     values (null, true, 'Third', 'rag') $$,
  '23505', null, 'two topics cannot share a slug');
select throws_ok(
  $$ update public.collections set published = true
      where id = 'ec000000-0000-0000-0000-000000000001' $$,
  '23514', null, 'a student''s topic is never published, whoever writes it');

-- Prepared answers belong to a topic, and publishing replaces one topic's only.
select is(
  public.replace_demo_answers(
    '[{"position": 1, "question": "Same?", "answer": [], "model": "m", "prompt_version": "p"}]'),
  1, 'without a topic, answers go to the RAG topic');
select is(
  public.replace_demo_answers(
    '[{"position": 1, "question": "Same?", "answer": [], "model": "m", "prompt_version": "p"}]',
    'ed000000-0000-0000-0000-000000000001'),
  1, 'another topic may have the same question at the same place');
select is(
  public.replace_demo_answers('[]', 'ed000000-0000-0000-0000-000000000001'), 0,
  'one topic''s answers can be emptied');
select is((select count(*)::int from public.demo_answers), 1, 'and the other topic keeps its own');
select throws_like(
  $$ select public.replace_demo_answers('[]', 'ec000000-0000-0000-0000-000000000001') $$,
  'not_a_demo_topic', 'answers cannot be published into a student''s topic');
select throws_like(
  $$ delete from public.collections where id = 'ed000000-0000-0000-0000-000000000001' $$,
  'demo_protected%', 'a second demo topic is protected from deletion too');

-- ── what a signed-in student may write ──────────────────────────────────────────────────────
create policy "pgtap: every collection is visible" on public.collections
  for select to authenticated using (true);
set local role authenticated;
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000001', false);

select lives_ok(pg_temp.create_topic('e0000000-0000-0000-0000-000000000001', 'New'),
  'a student creates a topic');
select throws_ok(pg_temp.create_topic('e0000000-0000-0000-0000-000000000002', 'For them'),
  '42501', null, 'not for someone else');
select throws_ok(
  $$ insert into public.collections (owner_id, name, is_demo)
     values (null, 'My demo', true) $$,
  '42501', null, 'not a demo topic');
select throws_ok(
  $$ insert into public.collections (owner_id, name, research_topic)
     values ('e0000000-0000-0000-0000-000000000001', 'x', 'y') $$,
  '42501', null, 'creating sets an owner and a name, no other column');
select throws_ok(pg_temp.create_topic('e0000000-0000-0000-0000-000000000001', '   '),
  '23514', null, 'a name cannot be blank');
select throws_ok(
  pg_temp.create_topic('e0000000-0000-0000-0000-000000000001', repeat('x', 61)),
  '23514', null, 'or longer than 60 characters');

select is(pg_temp.renamed('ec000000-0000-0000-0000-000000000001'), 1, 'renames their own');
select is(pg_temp.renamed('ec000000-0000-0000-0000-000000000002'), 0, 'not another''s');
select is(pg_temp.renamed('00000000-0000-0000-0000-0000000000de'), 0, 'not the demo');
select throws_ok(
  $$ update public.collections set owner_id = 'e0000000-0000-0000-0000-000000000002'
      where id = 'ec000000-0000-0000-0000-000000000001' $$,
  '42501', null, 'cannot hand a topic to someone else');
select throws_ok(
  $$ update public.collections set is_demo = true
      where id = 'ec000000-0000-0000-0000-000000000001' $$,
  '42501', null, 'the name and the research topic are the only columns they change');
select throws_ok(
  $$ update public.collections set created_at = now()
      where id = 'ec000000-0000-0000-0000-000000000001' $$,
  '42501', null, 'not even when it was made');
select is(pg_temp.removed('ec000000-0000-0000-0000-000000000002'), 0, 'cannot delete another''s');
select is(pg_temp.removed('00000000-0000-0000-0000-0000000000de'), 0, 'cannot delete the demo');

-- The limit: they have 2 now; 8 more fit.
select lives_ok(
  $$ do $do$ begin
       for i in 3..10 loop
         insert into public.collections (owner_id, name)
         values ('e0000000-0000-0000-0000-000000000001', 'T' || i);
       end loop;
     end $do$ $$,
  'ten topics are allowed');
select throws_ok(pg_temp.create_topic('e0000000-0000-0000-0000-000000000001', 'Eleventh'),
  'PT409', 'topic_limit_reached', 'an eleventh is refused, readably');
select is(pg_temp.removed('ec000000-0000-0000-0000-000000000001'), 1, 'deletes their own');
select lives_ok(pg_temp.create_topic('e0000000-0000-0000-0000-000000000001', 'Again'),
  'which frees the place');

-- ── an anonymous session writes nothing, even with an id that owns a topic ──────────────────
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000002', true);
select throws_ok(pg_temp.create_topic('e0000000-0000-0000-0000-000000000002', 'Anon'),
  '42501', null, 'anonymous: no create');
select is(pg_temp.renamed('ec000000-0000-0000-0000-000000000002'), 0, 'anonymous: no rename');
select is(pg_temp.removed('ec000000-0000-0000-0000-000000000002'), 0, 'anonymous: no delete');
select is(pg_temp.renamed('00000000-0000-0000-0000-0000000000de'), 0, 'anonymous: not the demo');

-- No session at all.
reset role;
select ok(
  not has_table_privilege('anon', 'public.collections', 'insert')
  and not has_table_privilege('anon', 'public.collections', 'update'),
  'the signed-out role has no insert or update at all');

-- Asked a second way, on a topic nothing else has touched. The read rule is widened for this whole
-- file (see "pgtap: every collection is visible" above), so the delete and update rules must
-- refuse on their own, not because the read rule happens to hide the row.
set local role authenticated;
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000001', false);
select is(pg_temp.removed('ec000000-0000-0000-0000-000000000003'), 0,
  'another student''s topic cannot be deleted, even when it can be seen');
select is(pg_temp.renamed('ec000000-0000-0000-0000-000000000003'), 0,
  'nor renamed, even when it can be seen');

-- ── a topic that is not published is not readable ──────────────────────────────────────────
-- Put the real read rule back first (the widened one was only for the tests above).
reset role;
drop policy "pgtap: every collection is visible" on public.collections;
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status)
values ('ed000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-0000000000e1',
        'demo/hidden.pdf', 'hidden.pdf', 1000, 'ready');
set local role authenticated;
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000001', false);
select is((select count(*)::int from public.collections where slug = 'exoplanets'), 0,
  'a student cannot see a demo topic that is not published');
select is((select count(*)::int from public.papers where original_filename = 'hidden.pdf'), 0,
  'nor its papers');
select pg_temp.sign_in('e0000000-0000-0000-0000-000000000002', true);
select is((select count(*)::int from public.collections where slug = 'exoplanets'), 0,
  'nor can an anonymous session');
reset role;
update public.collections set published = true where slug = 'exoplanets';
set local role authenticated;
select is((select count(*)::int from public.papers where original_filename = 'hidden.pdf'), 1,
  'once published, its papers can be read');

select * from finish();
rollback;
