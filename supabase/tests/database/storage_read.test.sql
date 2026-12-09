-- Who may read a file in the `papers` bucket, which is also who may sign a download URL for it
-- (the PDF viewer, slice 2.4). The HTTP tests cover the real calls; this covers what they cannot
-- set up: a file sitting in an anonymous session's own folder, which the API never allows to be
-- made. An anonymous session must not read even that. Everything is rolled back.
begin;
create extension if not exists pgtap with schema extensions;
select plan(4);

insert into storage.objects (bucket_id, name) values
  ('papers', 'd0000000-0000-0000-0000-000000000001/mine.pdf'),
  ('papers', 'd0000000-0000-0000-0000-000000000002/theirs.pdf'),
  ('papers', 'demo/storage-read-test.pdf');

create temp table seen (caller text, names text[]);
grant all on seen to public;

create function pg_temp.measure(caller text, anonymous boolean) returns void
language plpgsql as $$
begin
  perform set_config('request.jwt.claims', json_build_object(
    'sub', 'd0000000-0000-0000-0000-000000000001', 'role', 'authenticated',
    'is_anonymous', anonymous)::text, true);
  set local role authenticated;
  insert into seen
    select caller, coalesce(array_agg(name order by name), '{}') from storage.objects
     where bucket_id = 'papers' and (name like 'd0000000-%' or name = 'demo/storage-read-test.pdf');
  reset role;
end $$;

select pg_temp.measure('student', false);
select pg_temp.measure('anonymous', true);

select is(
  (select names from seen where caller = 'student'),
  array['d0000000-0000-0000-0000-000000000001/mine.pdf', 'demo/storage-read-test.pdf'],
  'a student reads their own folder and the demo, nothing else');
select is(
  (select names from seen where caller = 'anonymous'),
  array['demo/storage-read-test.pdf'],
  'an anonymous session reads the demo only, even with a file under its own id');

select set_config('request.jwt.claims', '{"role": "anon"}', true);
set local role anon;
select is(
  (select count(*) from storage.objects where bucket_id = 'papers'), 0::bigint,
  'no session reads nothing');
reset role;

select is(
  (select public from storage.buckets where id = 'papers'), false, 'the bucket is private');

select * from finish();
rollback;
