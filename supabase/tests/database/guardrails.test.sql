-- Slice 2.7: the monthly processing cap, the library cap, the question slot and the demo guard.
-- Run with `supabase test db` (pgTAP). Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(53);

-- Three students and one demo visitor (99). The ids end in their number.
insert into auth.users (id, is_anonymous)
select ('f0000000-0000-0000-0000-0000000000' || lpad(n::text, 2, '0'))::uuid, n = 99
  from unnest(array[1, 2, 3, 99]) as n;

create function pg_temp.uid(n int) returns uuid language sql immutable as $$
  select ('f0000000-0000-0000-0000-0000000000' || lpad(n::text, 2, '0'))::uuid
$$;
create function pg_temp.library(n int) returns uuid language sql immutable as $$
  select ('fc000000-0000-0000-0000-0000000000' || lpad(n::text, 2, '0'))::uuid
$$;
insert into public.collections (id, owner_id, name)
select pg_temp.library(n), pg_temp.uid(n), 'Library' from generate_series(1, 3) n;

create function pg_temp.act_as(n int) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object(
    'sub', pg_temp.uid(n), 'role', 'authenticated', 'is_anonymous', n = 99)::text, true)
$$;
-- A new paper of student n, as the upload intent makes it. `tag` tells papers apart.
create function pg_temp.add(n int, tag text) returns void language sql as $$
  insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status)
  select md5(tag)::uuid, pg_temp.library(n), pg_temp.uid(n) || '/' || md5(tag)::uuid || '.pdf',
         'x.pdf', 10, 'uploading'
$$;
-- The file arrives (as the database owner: Storage writes this row)...
create function pg_temp.arrive(n int, tag text) returns void language sql as $$
  insert into storage.objects (bucket_id, name, metadata)
  values ('papers', pg_temp.uid(n) || '/' || md5(tag)::uuid || '.pdf', '{"size": 10}')
$$;
-- ...and the completion step, which queues the paper for the worker.
create function pg_temp.complete(tag text) returns void language sql as $$
  update public.papers set status = 'uploaded' where id = md5(tag)::uuid
$$;
create function pg_temp.counted() returns int language sql security definer as $$
  select coalesce((select papers from private.parse_month
                    where month = date_trunc('month', now() at time zone 'utc')::date), 0)
$$;

-- ── the monthly processing cap ─────────────────────────────────────────────────────────────
select is(
  (select string_agg(column_name || '=' || column_default, ' ' order by column_name)
     from information_schema.columns
    where table_schema = 'private' and table_name = 'quota_settings' and column_name like '%\_cap'),
  'active_library_cap=25 monthly_parse_cap=100 student_parse_cap=40',
  'out of the box: 100 papers a month, 25 libraries, 40 papers a student');

update private.quota_settings set monthly_parse_cap = 2, active_library_cap = 1000,
  student_parse_cap = 1000;
delete from private.parse_month;
-- Last month was far over: it must not matter.
insert into private.parse_month values
  ((date_trunc('month', now() at time zone 'utc') - interval '1 month')::date, 999);

set local role authenticated;
select pg_temp.act_as(1);
select lives_ok($$ select pg_temp.add(1, 'p1'), pg_temp.add(1, 'p2'), pg_temp.add(1, 'p3') $$,
  'with the month empty, papers can be added; last month''s count does not matter');
select is(pg_temp.counted(), 0, 'adding a paper counts nothing: only sending it to be read does');
reset role;
select pg_temp.arrive(1, 'p1'), pg_temp.arrive(1, 'p2'), pg_temp.arrive(1, 'p3');
set local role authenticated;
select lives_ok($$ select pg_temp.complete('p1') $$, 'the first paper is sent to be read');
select lives_ok($$ select pg_temp.complete('p2') $$, 'the second takes the last place');
select is(pg_temp.counted(), 2, 'both are counted');
select throws_ok($$ select pg_temp.complete('p3') $$, 'PT409', 'processing_full',
  'a third, added before the month filled, is refused at completion');
select is((select status from public.papers where id = md5('p3')::uuid), 'uploading',
  '...and stays unqueued');
select is(pg_temp.counted(), 2, '...and is not counted');
select throws_ok($$ select pg_temp.add(1, 'p4') $$, 'PT409', 'processing_full',
  'once the month is full, no new paper can even be added: nothing is stored');
delete from public.papers where id = md5('p1')::uuid;
select throws_ok($$ select pg_temp.add(1, 'p4') $$, 'PT409', 'processing_full',
  'deleting a paper gives nothing back: its reading has been paid for');
select throws_ok($$ select * from private.parse_month $$, '42501', null,
  'a student cannot read the count');
reset role;
select set_config('request.jwt.claims', '', true);
set local role service_role;
select lives_ok($$ insert into public.papers (collection_id, storage_path, original_filename, file_size_bytes)
                   values ('00000000-0000-0000-0000-0000000000de', 'demo/cap.pdf', 'cap.pdf', 1) $$,
  'the demo''s papers, added with the service role, are not capped');
reset role;

-- ── each student's monthly limit (D39 g) ───────────────────────────────────────────────────
delete from public.papers where collection_id in (select pg_temp.library(n) from generate_series(1, 3) n);
delete from private.parse_month;
delete from private.parse_student_month;
update private.quota_settings set monthly_parse_cap = 1000, student_parse_cap = 2;
-- Student 1 was far over last month: it must not matter.
insert into private.parse_student_month values
  (pg_temp.uid(1), (date_trunc('month', now() at time zone 'utc') - interval '1 month')::date, 999);
create function pg_temp.counted_for(n int) returns int language sql security definer as $$
  select coalesce((select papers from private.parse_student_month
                    where user_id = pg_temp.uid(n)
                      and month = date_trunc('month', now() at time zone 'utc')::date), 0)
$$;

set local role authenticated;
select pg_temp.act_as(1);
select lives_ok($$ select pg_temp.add(1, 's1'), pg_temp.add(1, 's2'), pg_temp.add(1, 's3') $$,
  'a student with nothing processed this month can add papers');
reset role;
select pg_temp.arrive(1, 's1'), pg_temp.arrive(1, 's2'), pg_temp.arrive(1, 's3');
set local role authenticated;
select lives_ok($$ select pg_temp.complete('s1') $$, 'their first paper is sent to be read');
select lives_ok($$ select pg_temp.complete('s2') $$, 'the second takes their last place');
select is(pg_temp.counted_for(1), 2, 'both are counted against them');
select throws_ok($$ select pg_temp.complete('s3') $$, 'PT409', 'student_limit_reached',
  'a third, added before, is refused at completion');
select is((select status from public.papers where id = md5('s3')::uuid), 'uploading',
  '...and stays unqueued');
select is(pg_temp.counted(), 2, '...and takes no place from the site''s month');
select throws_ok($$ select pg_temp.add(1, 's4') $$, 'PT409', 'student_limit_reached',
  'and no new paper of theirs can be added: nothing is stored');
delete from public.papers where id = md5('s1')::uuid;
select throws_ok($$ select pg_temp.add(1, 's4') $$, 'PT409', 'student_limit_reached',
  'deleting a paper gives nothing back, so re-uploading cannot spend the site''s month');
select throws_ok($$ select * from private.parse_student_month $$, '42501', null,
  'a student cannot read the counts');
select pg_temp.act_as(2);
select lives_ok($$ select pg_temp.add(2, 's5') $$, 'another student is not affected');
reset role;
select pg_temp.arrive(2, 's5');
set local role authenticated;
select lives_ok($$ select pg_temp.complete('s5') $$, '...and has their own places');
select is(pg_temp.counted_for(2), 1, '...counted separately');
-- The site fills: the student's count must not move for a paper that was refused.
reset role;
update private.quota_settings set student_parse_cap = 1000;
set local role authenticated;
select pg_temp.act_as(2);
select pg_temp.add(2, 's6');
reset role;
select pg_temp.arrive(2, 's6');
update private.quota_settings set monthly_parse_cap = 3;
set local role authenticated;
select throws_ok($$ select pg_temp.complete('s6') $$, 'PT409', 'processing_full',
  'with room of their own but a full site, the site''s reason is given');
select is(pg_temp.counted_for(2), 1, '...and the refused paper is not counted against them');
reset role;

-- ── the library cap ────────────────────────────────────────────────────────────────────────
delete from public.papers where collection_id in (select pg_temp.library(n) from generate_series(1, 3) n);
update private.quota_settings set monthly_parse_cap = 1000000, student_parse_cap = 1000000,
  active_library_cap = 1 + (select count(distinct c.owner_id) from public.papers p
                              join public.collections c on c.id = p.collection_id
                             where c.owner_id is not null);
set local role authenticated;
select pg_temp.act_as(1);
select lives_ok($$ select pg_temp.add(1, 'l1') $$, 'a first paper takes the last library place');
select pg_temp.act_as(2);
select throws_ok($$ select pg_temp.add(2, 'l2') $$, 'PT409', 'libraries_full',
  'the next library''s first paper is refused');
select pg_temp.act_as(1);
select lives_ok($$ select pg_temp.add(1, 'l3') $$,
  'a library that already holds a paper can still add more');
select throws_ok($$ select pg_temp.add(2, 'l2') $$, '42501', null,
  'adding to someone else''s library is refused by row-level security, not by the cap');
delete from public.papers where collection_id = pg_temp.library(1);
select pg_temp.act_as(2);
select lives_ok($$ select pg_temp.add(2, 'l2') $$, 'an emptied library frees its place');
reset role;

-- ── one question in flight ─────────────────────────────────────────────────────────────────
create temp table slot (name text, token uuid);
grant all on slot to authenticated;
set local role authenticated;
select pg_temp.act_as(1);
insert into slot values ('first', public.begin_question());
select ok((select token is not null from slot where name = 'first'), 'a first question gets a slot');
select is(public.begin_question(), null, 'a second one, while it runs, does not');
select pg_temp.act_as(99);
select ok(public.begin_question() is not null, 'another session (a demo visitor) has its own');
select is(public.end_question((select token from slot where name = 'first')), false,
  'nobody else can free it, even knowing the token');
select pg_temp.act_as(1);
select is(public.end_question(gen_random_uuid()), false, 'nor can its owner without the token');
select is(public.begin_question(), null, '...so it is still taken');
select is(public.end_question((select token from slot where name = 'first')), true,
  'the token frees it');
insert into slot values ('second', public.begin_question());
select ok((select token is not null from slot where name = 'second'), '...and the next can start');
reset role;
update private.questions_in_flight set expires_at = now() where user_id = pg_temp.uid(1);
set local role authenticated;
select ok(public.begin_question() is not null, 'a slot that expired can be taken again');
select is(public.end_question((select token from slot where name = 'second')), false,
  '...and the request that lost it cannot free the new one');
reset role;

-- ── a demo visit is recorded, so the clean-up can tell which sessions are unused ───────────
set local role authenticated;
select pg_temp.act_as(99);
select lives_ok($$ select public.record_usage('activity'), public.record_usage('activity') $$,
  'a demo visitor can report activity, twice in a day');
select is(
  (select format('%s row, %s questions', count(*), sum(questions)) from public.usage_daily
    where user_id = pg_temp.uid(99)),
  '1 row, 0 questions', '...which leaves one row for today and spends nothing');
reset role;

-- ── the demo guard ─────────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims', '', true);
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status) values
  (md5('cited')::uuid, '00000000-0000-0000-0000-0000000000de', 'demo/cited.pdf', 'c.pdf', 1, 'ready'),
  (md5('uncited')::uuid, '00000000-0000-0000-0000-0000000000de', 'demo/uncited.pdf', 'u.pdf', 1, 'ready');
insert into public.chunks (id, paper_id, ordinal, page_start, page_end, text, chunker_version) values
  (md5('cited-chunk')::uuid, md5('cited')::uuid, 0, 1, 1, 'x', 'test');
insert into public.demo_answers (position, question, answer, model, prompt_version) values
  (900, 'guard?', jsonb_build_array(
     jsonb_build_object('id', 's1', 'text', 'x', 'citations', jsonb_build_array()),
     jsonb_build_object('id', 's2', 'text', 'y', 'citations', jsonb_build_array(md5('cited-chunk')::uuid))),
   'test', 'test');

set local role service_role;
select throws_like($$ delete from public.collections where is_demo $$, 'demo_protected%',
  'the service role cannot delete the demo collection');
select throws_like($$ update public.collections set is_demo = false, owner_id = pg_temp.uid(1) where is_demo $$,
  'demo_protected%', '...nor turn it into an ordinary one first');
select lives_ok($$ update public.collections set name = name where is_demo $$,
  '...though it can still be edited');
select throws_like($$ delete from public.papers where id = md5('cited')::uuid $$, 'demo_protected%',
  'the service role cannot delete a demo paper a published answer cites');
select throws_like($$ update public.papers set collection_id = pg_temp.library(1) where id = md5('cited')::uuid $$,
  'demo_protected%', '...nor move it out of the demo');
select lives_ok($$ delete from public.papers where id = md5('uncited')::uuid $$,
  'a demo paper no answer cites can be deleted');
delete from public.demo_answers where position = 900;
select lives_ok($$ delete from public.papers where id = md5('cited')::uuid $$,
  'once no answer cites it, it can be deleted');
reset role;
select throws_like($$ delete from public.collections where is_demo $$, 'demo_protected%',
  'even the database owner is stopped');

select * from finish();
rollback;
