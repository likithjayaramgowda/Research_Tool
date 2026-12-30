-- Structural checks on the database itself, run with `supabase test db` (pgTAP).
--
-- The HTTP tests in supabase/tests/isolation prove behaviour for the tables they know about.
-- These catch the thing they can't: a new table added later without RLS, or with the API roles'
-- default privileges left wide open.
begin;
create extension if not exists pgtap with schema extensions;
select plan(21);

select is(
  (select count(*)::int from pg_tables where schemaname = 'public'),
  12,
  'public has exactly the twelve LitLens tables (a new table needs isolation tests too)'
);

select is(
  (select coalesce(array_agg(tablename::text order by tablename), '{}')
     from pg_tables where schemaname = 'public' and not rowsecurity),
  '{}'::text[],
  'every table in public has row level security enabled'
);

-- D31: the four hand-written rules, plus the restrictive guard on new rows. All for signed-in
-- sessions only; every write rule asks signed_in_uid(), which is NULL for anonymous sessions.
select is(
  (select array_agg(format('%s|%s|%s|%s', policyname, cmd, permissive, array_to_string(roles, ',')) order by policyname)
     from pg_policies where schemaname = 'public' and tablename = 'papers'
      and coalesce(qual, '') || coalesce(with_check, '') like '%signed_in_uid()%'),
  array[
    'papers: add to own collection|INSERT|PERMISSIVE|authenticated',
    'papers: delete own|DELETE|PERMISSIVE|authenticated',
    'papers: new rows start empty|INSERT|RESTRICTIVE|authenticated',
    'papers: see own and demo|SELECT|PERMISSIVE|authenticated',
    'papers: update own|UPDATE|PERMISSIVE|authenticated'
  ],
  'papers has exactly the D31 policies and the insert guard, all going through signed_in_uid()'
);

select is(
  (select format('table=%s authenticated=%s anon=%s',
     has_table_privilege('authenticated', 'public.papers', 'UPDATE'),
     (select string_agg(attname::text, ',' order by attname::text) from pg_attribute
       where attrelid = 'public.papers'::regclass and attnum > 0 and not attisdropped
         and has_column_privilege('authenticated', attrelid, attnum, 'UPDATE')),
     has_any_column_privilege('anon', 'public.papers', 'UPDATE'))),
  'table=f authenticated=status,title anon=f',
  'a user may update only title, and status through the guarded step (D31 as amended)'
);

select is(
  (select coalesce(array_agg(format('%s:%s', table_name, privilege_type) order by 1), '{}')
     from information_schema.role_table_grants
    where grantee = 'anon' and table_schema = 'public'),
  array['eval_runs:SELECT'],
  'with no session, the only thing the anon role can do is read eval_runs'
);

select is(
  (select count(*)::int from information_schema.role_table_grants
    where grantee in ('anon', 'authenticated') and table_schema = 'public'
      and privilege_type = 'TRUNCATE'),
  0,
  'no API role can TRUNCATE (TRUNCATE ignores RLS)'
);

select is(
  (select public from storage.buckets where id = 'papers'),
  false,
  'the papers bucket is private'
);

select is(
  (select array_agg(c.slug::text) from public.collections c where c.is_demo and c.published),
  array['rag'],
  'the migrations leave one published demo topic'
);

-- D22: the privileged write path stays one narrow, reviewed function.
select is(
  (select array_agg(p.proname::text order by p.proname)
     from pg_proc p where p.pronamespace = 'public'::regnamespace and p.prosecdef),
  array['handle_new_user', 'record_usage'],
  'the only SECURITY DEFINER functions in public are the auth trigger and record_usage (D22)'
);

-- Slice 2.7: the private schema is not reachable over REST, but its privileged functions are
-- listed too, so a new one is a decision someone sees.
select is(
  (select array_agg(format('%s %s', p.proname, p.proconfig) order by p.proname)
     from pg_proc p where p.pronamespace = 'private'::regnamespace and p.prosecdef),
  array[
    'can_read_collection {"search_path=\"\""}',
    'count_parse {"search_path=\"\""}',
    'enforce_site_caps {"search_path=\"\""}',
    'free_question_slot {"search_path=\"\""}',
    'owns_collection {"search_path=\"\""}',
    'paper_collection {"search_path=\"\""}',
    'request_account_deletion {"search_path=\"\""}',
    'take_question_slot {"search_path=\"\""}',
    'take_source_turn {"search_path=\"\""}'
  ],
  'the SECURITY DEFINER functions in private are exactly these, each with an empty search_path'
);

select is(
  (select proconfig from pg_proc where oid = 'public.record_usage(text, integer)'::regprocedure),
  array['search_path=""'],
  'record_usage runs with an empty search_path'
);

select ok(
  not has_function_privilege('anon', 'public.record_usage(text, integer)', 'execute')
  and has_function_privilege('authenticated', 'public.record_usage(text, integer)', 'execute'),
  'record_usage needs a session: authenticated may call it, anon may not'
);

select ok(
  not has_function_privilege('authenticated', 'private.daily_allowance(text, boolean)', 'execute'),
  'API roles cannot call private.daily_allowance directly'
);

select ok(
  not has_column_privilege('authenticated', 'public.profiles', 'last_active_at', 'UPDATE'),
  'users cannot set profiles.last_active_at; only record_usage does (D9, D22)'
);

-- D24: the global quota lives where no API role can touch it.
select is(
  (select count(*)::int from information_schema.role_table_grants
    where table_schema = 'private' and grantee in ('anon', 'authenticated', 'public')),
  0,
  'API roles have no privilege on any table in the private schema'
);

select ok(
  exists (select 1 from pg_constraint
           where conname = 'usage_global_within_ceiling'
             and conrelid = 'private.usage_global'::regclass),
  'the global counter cannot exceed its ceiling, whatever code writes it'
);

-- Slice 1.1: the upload limits cannot be raced or skipped, and Storage takes a file only for a
-- paper waiting for it.
select is(
  (select format('%s|%s', t.tgenabled, p.prosecdef) from pg_trigger t join pg_proc p on p.oid = t.tgfoid
    where t.tgrelid = 'public.papers'::regclass and t.tgname = 'papers_enforce_upload_limits'),
  'O|f',
  'the upload limits trigger is on, and is not security definer (D22)'
);

select is(
  (select array_agg(format('%s|%s', policyname, cmd) order by policyname)
     from pg_policies where schemaname = 'storage' and tablename = 'objects'),
  array[
    'papers bucket: delete from own folder|DELETE',
    'papers bucket: read own folder or demo|SELECT',
    'papers bucket: upload for a waiting paper|INSERT'
  ],
  'Storage lets a session read, delete, and upload for a waiting paper; nothing replaces a file'
);

select is(
  (select array_agg(format('%s|%s|%s', t.tgname, t.tgenabled, p.prosecdef) order by t.tgname)
     from pg_trigger t join pg_proc p on p.oid = t.tgfoid
    where t.tgrelid = 'public.papers'::regclass and t.tgname in ('papers_guard_status', 'papers_queue_parse_job')),
  array['papers_guard_status|O|f', 'papers_queue_parse_job|O|f'],
  'the status guard and the parse-job trigger are on, and neither is security definer'
);

select is(
  (select format('rls=%s anon=%s delete=%s read=%s',
     c.relrowsecurity,
     has_schema_privilege('anon', 'pgmq', 'usage'),
     has_table_privilege('authenticated', c.oid, 'DELETE') or has_table_privilege('authenticated', c.oid, 'UPDATE'),
     has_column_privilege('authenticated', c.oid, 'message', 'SELECT'))
     from pg_class c where c.oid = 'pgmq.q_parse_jobs'::regclass),
  'rls=t anon=f delete=f read=f',
  'the parse queue: row security on, nothing for anon, users cannot read, change or delete jobs'
);

-- Slice 1.2: the declared size is checked against the stored one, and a new paper's date is the
-- database's (so the sweep of unfinished uploads cannot be dodged).
select ok(
  (select prosrc like '%file_larger_than_declared%' from pg_proc
    where oid = 'private.guard_paper_status()'::regprocedure)
  and exists (select 1 from pg_trigger where tgrelid = 'public.papers'::regclass
               and tgname = 'papers_stamp_new' and tgenabled = 'O'),
  'the status guard compares sizes, and new papers are dated by the database'
);

select * from finish();
rollback;
