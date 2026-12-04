-- Slices 1.2 to 1.4: who may drive the worker's functions, and what Realtime publishes.
begin;
create extension if not exists pgtap with schema extensions;
select plan(8);

create temp view worker_functions as
  select p.oid, p.proname, p.prosecdef
    from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public' and (p.proname like 'parse\_jobs\_%' or p.proname = 'replace_chunks');

select is((select count(*)::int from worker_functions), 5, 'the five worker functions exist');
select is((select count(*)::int from worker_functions where prosecdef), 0,
          'none is security definer (D22)');
select is(
  (select count(*)::int from worker_functions f
    where has_function_privilege('anon', f.oid, 'execute')
       or has_function_privilege('authenticated', f.oid, 'execute')),
  0, 'no API role may execute any of them');
select is(
  (select count(*)::int from worker_functions f
    where has_function_privilege('service_role', f.oid, 'execute')),
  5, 'the service role may execute all of them');

select ok(
  (select pubinsert and pubupdate and not pubdelete and not pubtruncate and not puballtables
     from pg_publication where pubname = 'supabase_realtime'),
  'Realtime publishes inserts and updates only: a delete cannot be checked against a policy');
select is(
  (select array_agg(schemaname || '.' || tablename order by 1) from pg_publication_tables
    where pubname = 'supabase_realtime'),
  array['public.papers'], 'and only for papers');
select ok(
  (select relrowsecurity from pg_class where oid = 'public.papers'::regclass),
  'papers has row security, which is what Realtime applies');

-- The worker's replace, for a paper that does not exist.
set local role service_role;
select is(public.replace_chunks('e9000000-0000-0000-0000-000000000009', '[]'), false,
          'chunks for a missing paper are not written');

select * from finish();
rollback;
