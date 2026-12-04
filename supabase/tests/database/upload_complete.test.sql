-- Finishing an upload (slice 1.1): the one status step a user may take, and the job it queues.
begin;
create extension if not exists pgtap with schema extensions;
select plan(14);

insert into auth.users (id, is_anonymous) values
  ('d0000000-0000-0000-0000-000000000001', false),
  ('d0000000-0000-0000-0000-000000000002', false);
insert into public.collections (id, owner_id, name) values
  ('dc000000-0000-0000-0000-000000000001', 'd0000000-0000-0000-0000-000000000001', 'mine'),
  ('dc000000-0000-0000-0000-000000000002', 'd0000000-0000-0000-0000-000000000002', 'theirs');
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status) values
  ('d1000000-0000-0000-0000-000000000001', 'dc000000-0000-0000-0000-000000000001', 'd0000000-0000-0000-0000-000000000001/here.pdf', 'here.pdf', 1, 'uploading'),
  ('d1000000-0000-0000-0000-000000000002', 'dc000000-0000-0000-0000-000000000001', 'd0000000-0000-0000-0000-000000000001/missing.pdf', 'missing.pdf', 1, 'uploading'),
  ('d1000000-0000-0000-0000-000000000003', 'dc000000-0000-0000-0000-000000000001', 'd0000000-0000-0000-0000-000000000001/ready.pdf', 'ready.pdf', 1, 'ready'),
  ('d1000000-0000-0000-0000-000000000004', 'dc000000-0000-0000-0000-000000000002', 'd0000000-0000-0000-0000-000000000002/theirs.pdf', 'theirs.pdf', 1, 'uploaded'),
  ('d1000000-0000-0000-0000-000000000005', '00000000-0000-0000-0000-0000000000de', 'demo/queue.pdf', 'queue.pdf', 1, 'uploaded');
insert into storage.objects (bucket_id, name, metadata) values
  ('papers', 'd0000000-0000-0000-0000-000000000001/here.pdf', '{"size": 1}'),
  ('papers', 'd0000000-0000-0000-0000-000000000001/ready.pdf', '{"size": 1}');
delete from pgmq.q_parse_jobs;

create function pg_temp.sign_in(uid text) returns void language sql as $$
  select set_config('request.jwt.claims',
    json_build_object('sub', uid, 'role', 'authenticated', 'is_anonymous', false)::text, true);
$$;
create function pg_temp.step(paper int, status text) returns text language sql as $$
  select format('update public.papers set status = %L where id = %L', status,
                'd1000000-0000-0000-0000-00000000000' || paper);
$$;

set local role authenticated;
select pg_temp.sign_in('d0000000-0000-0000-0000-000000000001');

select throws_ok(pg_temp.step(2, 'uploaded'), '42501', 'status_change_refused',
  'not "uploaded" while the file is missing');
select throws_ok(pg_temp.step(1, 'ready'), '42501', 'status_change_refused', 'cannot jump to ready');
select throws_ok(pg_temp.step(1, 'reading'), '42501', 'status_change_refused', 'cannot jump to reading');
select throws_ok(pg_temp.step(3, 'uploaded'), '42501', 'status_change_refused',
  'only from uploading: a ready paper cannot go back, even with its file there');
select lives_ok(pg_temp.step(1, 'uploaded'), 'uploading -> uploaded with the file there');
select throws_ok(pg_temp.step(1, 'uploading'), '42501', 'status_change_refused', 'no way back');
select lives_ok(pg_temp.step(1, 'uploaded'), 'repeating the same status changes nothing');

-- The queue: users reach it only through pgmq in SQL, and only for their own uploaded paper.
select throws_ok(
  $$ select pgmq.send('parse_jobs', '{"paper_id": "d1000000-0000-0000-0000-000000000004"}') $$,
  '42501', null, 'cannot queue another user''s paper');
select throws_ok(
  $$ select pgmq.send('parse_jobs', '{"paper_id": "d1000000-0000-0000-0000-000000000005"}') $$,
  '42501', null, 'cannot queue a demo paper, although everyone can see it');
select throws_ok(
  $$ select pgmq.send('parse_jobs', '{"paper_id": "d1000000-0000-0000-0000-000000000003"}') $$,
  '42501', null, 'cannot queue a paper that is not just uploaded');
select throws_ok($$ select message from pgmq.q_parse_jobs $$, '42501', null, 'cannot read job messages');
select throws_ok($$ delete from pgmq.q_parse_jobs $$, '42501', null, 'cannot remove jobs');

reset role;
select is(
  (select array_agg(message ->> 'paper_id') from pgmq.q_parse_jobs),
  array['d1000000-0000-0000-0000-000000000001'],
  'the one completed paper queued exactly one job'
);
-- The worker (not an API role) writes any status, and queues nothing by doing so.
update public.papers set status = 'uploading' where id = 'd1000000-0000-0000-0000-000000000002';
update public.papers set status = 'uploaded' where id = 'd1000000-0000-0000-0000-000000000002';
select is((select count(*)::int from pgmq.q_parse_jobs), 1, 'a privileged status write is unaffected');

select * from finish();
rollback;
