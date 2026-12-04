-- The real size guard (slice 1.2, open item 13) and the creation stamp behind the sweep of
-- unfinished uploads (open item 14).
begin;
create extension if not exists pgtap with schema extensions;
select plan(8);

insert into auth.users (id, is_anonymous) values ('e0000000-0000-0000-0000-000000000001', false);
insert into public.collections (id, owner_id, name) values
  ('ec000000-0000-0000-0000-000000000001', 'e0000000-0000-0000-0000-000000000001', 'mine');
-- Four papers that each declared 100 bytes, and what Storage says actually arrived.
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, status)
select ('e1000000-0000-0000-0000-00000000000' || n)::uuid, 'ec000000-0000-0000-0000-000000000001',
       'e0000000-0000-0000-0000-000000000001/' || n || '.pdf', n || '.pdf', 100, 'uploading'
  from generate_series(1, 4) as n;
insert into storage.objects (bucket_id, name, metadata) values
  ('papers', 'e0000000-0000-0000-0000-000000000001/1.pdf', '{"size": 99}'),
  ('papers', 'e0000000-0000-0000-0000-000000000001/2.pdf', '{"size": 100}'),
  ('papers', 'e0000000-0000-0000-0000-000000000001/3.pdf', '{"size": 101}'),
  ('papers', 'e0000000-0000-0000-0000-000000000001/4.pdf', null);

create function pg_temp.step(paper int) returns text language sql as $$
  select format('update public.papers set status = %L where id = %L', 'uploaded',
                'e1000000-0000-0000-0000-00000000000' || paper);
$$;

set local role authenticated;
select set_config('request.jwt.claims',
  '{"sub": "e0000000-0000-0000-0000-000000000001", "role": "authenticated", "is_anonymous": false}', true);

select lives_ok(pg_temp.step(1), 'smaller than declared is fine');
select lives_ok(pg_temp.step(2), 'exactly the declared size is fine');
select throws_ok(pg_temp.step(3), '42501', 'file_larger_than_declared', 'one byte more is refused');
select throws_ok(pg_temp.step(4), '42501', 'file_larger_than_declared', 'a file of unknown size is refused');

-- A date the caller chooses is ignored, so nobody can hide a row from the sweep.
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes,
                           status, created_at, updated_at)
values ('e1000000-0000-0000-0000-000000000009', 'ec000000-0000-0000-0000-000000000001',
        'e0000000-0000-0000-0000-000000000001/e1000000-0000-0000-0000-000000000009.pdf', 'x.pdf', 1,
        'uploading', '2099-01-01', '2099-01-01');
select is(
  (select (created_at = now() and updated_at = now()) from public.papers
    where id = 'e1000000-0000-0000-0000-000000000009'),
  true, 'a user''s own insert is dated by the database');

reset role;
-- The worker and the seed (not API roles) may still set a date.
insert into public.papers (id, collection_id, storage_path, original_filename, file_size_bytes, created_at)
values ('e1000000-0000-0000-0000-000000000008', 'ec000000-0000-0000-0000-000000000001', 'old.pdf', 'old.pdf', 1, '2020-01-01');
select is(
  (select created_at from public.papers where id = 'e1000000-0000-0000-0000-000000000008'),
  '2020-01-01'::timestamptz, 'a privileged insert keeps its date');

select is(
  (select count(*)::int from pgmq.q_parse_jobs where message ->> 'paper_id' like 'e1%'),
  2, 'only the two accepted files queued a job');
select is(
  (select array_agg(status order by id) from public.papers where id::text like 'e1%' and right(id::text, 1) in ('3', '4')),
  array['uploading', 'uploading'], 'a refused paper stays waiting');

select * from finish();
rollback;
