-- Slice 2.7: what the daily clean-up deletes (D9), proven by shifting time: each student below
-- was last seen a different while ago. `now()` is the same instant for the whole transaction, so
-- "exactly 30 days" is exact. Run with `supabase test db` (pgTAP). Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(20);

-- 1: 90 days ago. 2: 30 days and one second. 3: exactly 30 days. 4: 29 days. 5: just now.
create temp table student (n int, seen interval);
insert into student values
  (1, '90 days'), (2, '30 days 1 second'), (3, '30 days'), (4, '29 days'), (5, '0');

create function pg_temp.uid(n int) returns uuid language sql immutable as $$
  select ('fa000000-0000-0000-0000-00000000000' || n)::uuid
$$;
insert into auth.users (id, is_anonymous) select pg_temp.uid(n), false from student;
update public.profiles p set last_active_at = now() - s.seen from student s where p.id = pg_temp.uid(s.n);
insert into public.collections (id, owner_id, name)
select md5('lib' || n)::uuid, pg_temp.uid(n), 'Library' from student;
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status)
select md5('paper' || n)::uuid, md5('lib' || n)::uuid, pg_temp.uid(n) || '/p.pdf', 'p.pdf', 1, 'ready'
  from student;
insert into public.chunks (paper_id, ordinal, page_start, page_end, text, chunker_version)
select md5('paper' || n)::uuid, i, 1, 1, 'x', 'test' from student, generate_series(0, 1) i;
-- Everyone has a saved question and its answer...
insert into public.messages (collection_id, role, content, model, prompt_version)
select md5('lib' || n)::uuid, r, 'saved', 'm', 'p' from student, unnest(array['user', 'assistant']) r;
-- ...and 6, gone 60 days, has only that: their papers were deleted by hand.
insert into auth.users (id, is_anonymous) values ('fa000000-0000-0000-0000-000000000006', false);
update public.profiles set last_active_at = now() - interval '60 days'
 where id = 'fa000000-0000-0000-0000-000000000006';
insert into public.collections (id, owner_id, name)
values (md5('lib6')::uuid, 'fa000000-0000-0000-0000-000000000006', 'Library');
insert into public.messages (collection_id, role, content) values (md5('lib6')::uuid, 'user', 'saved');
insert into storage.objects (bucket_id, name)
select 'papers', pg_temp.uid(n) || '/p.pdf' from student;
-- A file nothing points at, in a user folder and in the demo's.
insert into storage.objects (bucket_id, name) values
  ('papers', pg_temp.uid(5) || '/stray.pdf'), ('papers', 'demo/stray.pdf');

create function pg_temp.left_with_papers() returns text language sql as $$
  select string_agg(s.n::text, ',' order by s.n)
    from student s where exists (select 1 from public.papers p where p.id = md5('paper' || s.n)::uuid)
$$;
create function pg_temp.orphans() returns text language sql as $$
  select coalesce(string_agg(replace(f, 'fa000000-0000-0000-0000-00000000000', 'u'), ',' order by f), '')
    from public.orphaned_files() f where f like 'fa000000-%' or f like 'demo/%'
$$;
create function pg_temp.left_with_messages() returns text language sql as $$
  select string_agg(n::text, ',' order by n) from generate_series(1, 6) n
   where exists (select 1 from public.messages m where m.collection_id = md5('lib' || n)::uuid)
$$;
create function pg_temp.demo_papers() returns int language sql as $$
  select count(*)::int from public.papers where collection_id = '00000000-0000-0000-0000-0000000000de'
$$;
create temp table before as select pg_temp.demo_papers() as demo;
grant select on student, before to service_role, authenticated;

set local role authenticated;
select throws_ok($$ select public.delete_stale_papers() $$, '42501', null,
  'a signed-in session cannot run the clean-up');
select throws_ok($$ select public.orphaned_files() $$, '42501', null,
  '...nor list orphaned files');
reset role;
set local role anon;
select throws_ok($$ select public.delete_stale_papers() $$, '42501', null, 'nor can nobody');
reset role;

set local role service_role;
select is(public.delete_stale_papers(true), '{"libraries": 3, "papers": 2, "chunks": 4, "messages": 5}'::jsonb,
  'a dry run counts the three libraries not seen for more than 30 days');
select is(pg_temp.left_with_papers(), '1,2,3,4,5', '...and deletes nothing');
select is(pg_temp.left_with_messages(), '1,2,3,4,5,6', '...no saved questions either');
select is(pg_temp.orphans(), 'u5/stray.pdf', 'only the stray user file is orphaned so far');

select is(public.delete_stale_papers(), '{"libraries": 3, "papers": 2, "chunks": 4, "messages": 5}'::jsonb,
  'the real run reports the same counts');
select is(pg_temp.left_with_papers(), '3,4,5',
  'gone: 90 days and 30 days + 1 s. Kept: exactly 30 days, 29 days and today');
select is((select count(*)::int from public.chunks k
            where k.paper_id in (md5('paper1')::uuid, md5('paper2')::uuid)), 0,
  'their passages went with them');
select is(pg_temp.left_with_messages(), '3,4,5',
  'saved questions and answers go by the same 30 days, with or without papers');
select is((select count(*)::int from public.profiles where id in (pg_temp.uid(1), pg_temp.uid(2))), 2,
  'their accounts stay');
select is((select count(*)::int from public.collections where id in (md5('lib1')::uuid, md5('lib2')::uuid)), 2,
  '...and their libraries');
select is(pg_temp.demo_papers(), (select demo from before), 'the demo''s papers are untouched');
select is(pg_temp.orphans(), 'u1/p.pdf,u2/p.pdf,u5/stray.pdf',
  'their files are now orphaned, ready to be removed; the demo folder is never listed');
select is(public.delete_stale_papers(), '{"libraries": 0, "papers": 0, "chunks": 0, "messages": 0}'::jsonb,
  'running it again finds nothing');
reset role;

-- ── the demo exclusion, on its own ─────────────────────────────────────────────────────────
-- The demo has no owner, which already keeps it out of the join above. That second protection
-- would hide a missing `not c.is_demo`, so it is taken away here: the demo is given an owner
-- who has not been seen for a year.
alter table public.collections drop constraint collections_demo_has_no_owner;
update public.profiles set last_active_at = now() - interval '1 year' where id = pg_temp.uid(1);
update public.collections set owner_id = pg_temp.uid(1) where is_demo;
insert into public.messages (collection_id, role, content)
values ('00000000-0000-0000-0000-0000000000de', 'user', 'on the demo');
set local role service_role;
select is((public.delete_stale_papers(true) ->> 'papers')::int, 0,
  'even a demo with a long-gone owner is not up for deletion');
select public.delete_stale_papers();
select is(pg_temp.demo_papers(), (select demo from before), '...and its papers are still there');
select is((select count(*)::int from public.messages where content = 'on the demo'), 1,
  '...and so is a message saved on it');
reset role;
select ok((select demo from before) > 0, 'and there were demo papers to protect');

select * from finish();
rollback;
