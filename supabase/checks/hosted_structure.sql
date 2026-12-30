-- Read-only structural checks for a HOSTED project: the same assertions as
-- supabase/tests/database/rls_structure.test.sql, written as one SELECT.
--
-- Why this exists: `supabase test db --remote` (CLI 3.2.0) fails against the hosted project in
-- every file at `select plan(n)` ("function plan(integer) does not exist"), rolled back and
-- harmless (slice 0.5b). This runs the same checks without pgTAP, and cannot change anything:
--
--   supabase db query --remote --read-only -f supabase/checks/hosted_structure.sql
--
-- Every row must have ok = true. It is not under supabase/tests on purpose (that folder is for
-- files `supabase test db` runs, which must each be one rolled-back transaction).
--
-- Grants come from the catalog (pg_class.relacl), not information_schema.role_table_grants:
-- that view only shows grants the CURRENT role may see, so as the read-only role it silently
-- returns nothing and any "count = 0" check would pass vacuously.
with api_grants as (
  select n.nspname as schema, c.relname as rel, coalesce(r.rolname, 'PUBLIC') as grantee, a.privilege_type
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
   cross join lateral aclexplode(c.relacl) a
    left join pg_roles r on r.oid = a.grantee
   where n.nspname in ('public', 'private') and c.relkind in ('r', 'p', 'v', 'm', 'f')
)
select n, name, ok, actual from (values
 (1, 'public has exactly the twelve LitLens tables',
     (select count(*) from pg_tables where schemaname = 'public') = 12,
     (select count(*)::text from pg_tables where schemaname = 'public')),
 (2, 'every table in public has row level security enabled',
     not exists (select 1 from pg_tables where schemaname = 'public' and not rowsecurity),
     (select coalesce(string_agg(tablename, ','), 'none without RLS') from pg_tables where schemaname = 'public' and not rowsecurity)),
 (3, 'papers has exactly the D31 policies and the insert guard, all going through signed_in_uid()',
     (select array_agg(format('%s|%s|%s|%s', policyname, cmd, permissive, array_to_string(roles, ',')) order by policyname)
        from pg_policies where schemaname = 'public' and tablename = 'papers'
         and coalesce(qual, '') || coalesce(with_check, '') like '%signed_in_uid()%')
     = array[
       'papers: add to own collection|INSERT|PERMISSIVE|authenticated',
       'papers: delete own|DELETE|PERMISSIVE|authenticated',
       'papers: new rows start empty|INSERT|RESTRICTIVE|authenticated',
       'papers: see own and demo|SELECT|PERMISSIVE|authenticated',
       'papers: update own|UPDATE|PERMISSIVE|authenticated'],
     (select coalesce(string_agg(policyname || ' ' || cmd, '; ' order by policyname), 'no policies')
        from pg_policies where schemaname = 'public' and tablename = 'papers')),
 (4, 'with no session, anon can only read eval_runs',
     (select coalesce(array_agg(rel || ':' || privilege_type order by rel, privilege_type), '{}')
        from api_grants where schema = 'public' and grantee = 'anon') = array['eval_runs:SELECT'],
     (select coalesce(array_agg(rel || ':' || privilege_type order by rel, privilege_type), '{}')::text
        from api_grants where schema = 'public' and grantee = 'anon')),
 (5, 'no API role can TRUNCATE (TRUNCATE ignores RLS)',
     (select count(*) from api_grants where schema = 'public' and grantee in ('anon', 'authenticated') and privilege_type = 'TRUNCATE') = 0,
     (select count(*)::text from api_grants where schema = 'public' and grantee in ('anon', 'authenticated') and privilege_type = 'TRUNCATE')),
 (6, 'the papers bucket is private',
     (select public from storage.buckets where id = 'papers') = false,
     (select public::text from storage.buckets where id = 'papers')),
 (7, 'every demo topic has a slug, and the first one is published (D40)',
     not exists (select 1 from public.collections where is_demo and slug is null)
     and exists (select 1 from public.collections where is_demo and slug = 'rag' and published),
     (select coalesce(string_agg(format('%s=%s', slug, published), ',' order by position), 'none')
        from public.collections where is_demo)),
 (8, 'the only SECURITY DEFINER functions in public are handle_new_user and record_usage (D22)',
     (select array_agg(p.proname::text order by p.proname) from pg_proc p
       where p.pronamespace = 'public'::regnamespace and p.prosecdef) = array['handle_new_user', 'record_usage'],
     (select array_agg(p.proname::text order by p.proname)::text from pg_proc p
       where p.pronamespace = 'public'::regnamespace and p.prosecdef)),
 (9, 'record_usage runs with an empty search_path',
     (select proconfig from pg_proc where oid = 'public.record_usage(text, integer)'::regprocedure) = array['search_path=""'],
     (select proconfig::text from pg_proc where oid = 'public.record_usage(text, integer)'::regprocedure)),
 (10, 'record_usage needs a session: authenticated may call it, anon may not',
     not has_function_privilege('anon', 'public.record_usage(text, integer)', 'execute')
       and has_function_privilege('authenticated', 'public.record_usage(text, integer)', 'execute'),
     format('anon=%s authenticated=%s', has_function_privilege('anon', 'public.record_usage(text, integer)', 'execute'),
            has_function_privilege('authenticated', 'public.record_usage(text, integer)', 'execute'))),
 (11, 'API roles cannot call private.daily_allowance directly',
     not has_function_privilege('authenticated', 'private.daily_allowance(text, boolean)', 'execute'),
     has_function_privilege('authenticated', 'private.daily_allowance(text, boolean)', 'execute')::text),
 (12, 'users cannot set profiles.last_active_at; only record_usage does (D9, D22)',
     not has_column_privilege('authenticated', 'public.profiles', 'last_active_at', 'UPDATE'),
     has_column_privilege('authenticated', 'public.profiles', 'last_active_at', 'UPDATE')::text),
 (13, 'API roles have no privilege on any table in the private schema',
     (select count(*) from api_grants where schema = 'private' and grantee in ('anon', 'authenticated', 'PUBLIC')) = 0,
     (select count(*)::text from api_grants where schema = 'private' and grantee in ('anon', 'authenticated', 'PUBLIC'))),
 (14, 'the global counter cannot exceed its ceiling, whatever code writes it',
     exists (select 1 from pg_constraint where conname = 'usage_global_within_ceiling' and conrelid = 'private.usage_global'::regclass),
     exists (select 1 from pg_constraint where conname = 'usage_global_within_ceiling')::text),
 (15, 'a user may update only title, and status through the guarded step (D31 as amended)',
     not has_table_privilege('authenticated', 'public.papers', 'UPDATE')
       and not has_any_column_privilege('anon', 'public.papers', 'UPDATE')
       and (select array_agg(attname::text order by attname::text) from pg_attribute
             where attrelid = 'public.papers'::regclass and attnum > 0 and not attisdropped
               and has_column_privilege('authenticated', attrelid, attnum, 'UPDATE')) = array['status', 'title'],
     (select coalesce(string_agg(attname::text, ',' order by attname::text), 'none') from pg_attribute
       where attrelid = 'public.papers'::regclass and attnum > 0 and not attisdropped
         and has_column_privilege('authenticated', attrelid, attnum, 'UPDATE'))),
 (16, 'the upload limits trigger is on, and is not security definer (D22)',
     exists (select 1 from pg_trigger t join pg_proc p on p.oid = t.tgfoid
              where t.tgrelid = 'public.papers'::regclass and t.tgname = 'papers_enforce_upload_limits'
                and t.tgenabled = 'O' and not p.prosecdef),
     (select coalesce(string_agg(tgname, ','), 'none') from pg_trigger where tgrelid = 'public.papers'::regclass and not tgisinternal)),
 (17, 'Storage: read, delete, and upload only for a waiting paper; nothing replaces a file',
     (select array_agg(format('%s|%s', policyname, cmd) order by policyname)
        from pg_policies where schemaname = 'storage' and tablename = 'objects')
     = array[
       'papers bucket: delete from own folder|DELETE',
       'papers bucket: read own folder or demo|SELECT',
       'papers bucket: upload for a waiting paper|INSERT']
     and (select with_check like '%uploading%' from pg_policies
           where schemaname = 'storage' and policyname = 'papers bucket: upload for a waiting paper'),
     (select coalesce(string_agg(policyname || ' ' || cmd, '; ' order by policyname), 'none')
        from pg_policies where schemaname = 'storage' and tablename = 'objects')),
 (18, 'the status guard and the parse-job trigger are on, and neither is security definer',
     (select array_agg(format('%s|%s|%s', t.tgname, t.tgenabled, p.prosecdef) order by t.tgname)
        from pg_trigger t join pg_proc p on p.oid = t.tgfoid
       where t.tgrelid = 'public.papers'::regclass and t.tgname in ('papers_guard_status', 'papers_queue_parse_job'))
     = array['papers_guard_status|O|f', 'papers_queue_parse_job|O|f'],
     (select coalesce(string_agg(tgname, ',' order by tgname), 'none') from pg_trigger
       where tgrelid = 'public.papers'::regclass and not tgisinternal)),
 (19, 'the parse queue: row security on, nothing for anon, users cannot read, change or delete jobs',
     (select c.relrowsecurity
         and not has_schema_privilege('anon', 'pgmq', 'usage')
         and not has_table_privilege('authenticated', c.oid, 'DELETE')
         and not has_table_privilege('authenticated', c.oid, 'UPDATE')
         and not has_column_privilege('authenticated', c.oid, 'message', 'SELECT')
        from pg_class c where c.oid = to_regclass('pgmq.q_parse_jobs')),
     (select format('rls=%s policies=%s', c.relrowsecurity,
        (select count(*) from pg_policies where schemaname = 'pgmq' and tablename = 'q_parse_jobs'))
        from pg_class c where c.oid = to_regclass('pgmq.q_parse_jobs'))),
 (20, 'the status guard compares sizes, and new papers are dated by the database',
     (select prosrc like '%file_larger_than_declared%' and not prosecdef from pg_proc
       where oid = to_regprocedure('private.guard_paper_status()'))
     and exists (select 1 from pg_trigger where tgrelid = 'public.papers'::regclass
                  and tgname = 'papers_stamp_new' and tgenabled = 'O'),
     (select coalesce(string_agg(tgname, ',' order by tgname), 'none') from pg_trigger
       where tgrelid = 'public.papers'::regclass and not tgisinternal)),
 (21, 'the worker''s functions: five, for the service role only, none security definer (D22)',
     (select count(*) = 5 and not bool_or(p.prosecdef)
         and not bool_or(has_function_privilege('anon', p.oid, 'execute'))
         and not bool_or(has_function_privilege('authenticated', p.oid, 'execute'))
         and bool_and(has_function_privilege('service_role', p.oid, 'execute'))
        from pg_proc p join pg_namespace n on n.oid = p.pronamespace
       where n.nspname = 'public' and (p.proname like 'parse\_jobs\_%' or p.proname = 'replace_chunks')),
     (select coalesce(string_agg(p.proname, ',' order by p.proname), 'none')
        from pg_proc p join pg_namespace n on n.oid = p.pronamespace
       where n.nspname = 'public' and (p.proname like 'parse\_jobs\_%' or p.proname = 'replace_chunks'))),
 (22, 'Realtime publishes only papers, and only inserts and updates',
     (select pubinsert and pubupdate and not pubdelete and not pubtruncate and not puballtables
        from pg_publication where pubname = 'supabase_realtime')
     and (select array_agg(schemaname || '.' || tablename) from pg_publication_tables
           where pubname = 'supabase_realtime') = array['public.papers'],
     (select format('delete=%s truncate=%s tables=%s', pubdelete, pubtruncate,
        (select coalesce(string_agg(schemaname || '.' || tablename, ','), 'none')
           from pg_publication_tables where pubname = 'supabase_realtime'))
        from pg_publication where pubname = 'supabase_realtime')),
 (23, 'hybrid_search exists once and runs as the caller (security invoker), for authenticated only',
     (select count(*) = 1 and not bool_or(p.prosecdef)
         and not bool_or(has_function_privilege('anon', p.oid, 'execute'))
         and bool_and(has_function_privilege('authenticated', p.oid, 'execute'))
        from pg_proc p where p.pronamespace = 'public'::regnamespace and p.proname = 'hybrid_search'),
     (select coalesce(string_agg(format('definer=%s anon=%s authenticated=%s', p.prosecdef,
               has_function_privilege('anon', p.oid, 'execute'),
               has_function_privilege('authenticated', p.oid, 'execute')), '; '), 'missing')
        from pg_proc p where p.pronamespace = 'public'::regnamespace and p.proname = 'hybrid_search')),
 -- The new policy kept the old one's name, so it is told apart by what it says.
 (24, 'chunks has one policy: select, authenticated, through papers (the per-row functions are gone)',
     (select count(*) = 1
         and bool_and(cmd = 'SELECT' and roles = array['authenticated']::name[]
           and qual like '%FROM papers p%' and qual like '%p.id = chunks.paper_id%'
           and qual not like '%can_read_collection%' and qual not like '%paper_collection%')
        from pg_policies where schemaname = 'public' and tablename = 'chunks'),
     (select coalesce(string_agg(cmd || ' ' || regexp_replace(qual, '\s+', ' ', 'g'), '; '), 'no policies')
        from pg_policies where schemaname = 'public' and tablename = 'chunks')),
 (25, 'replace_demo_answers exists once, runs as the caller, for the service role only',
     (select count(*) = 1 and not bool_or(p.prosecdef)
         and not bool_or(has_function_privilege('anon', p.oid, 'execute'))
         and not bool_or(has_function_privilege('authenticated', p.oid, 'execute'))
         and bool_and(has_function_privilege('service_role', p.oid, 'execute'))
        from pg_proc p where p.pronamespace = 'public'::regnamespace and p.proname = 'replace_demo_answers'),
     (select coalesce(string_agg(format('definer=%s anon=%s authenticated=%s service=%s', p.prosecdef,
               has_function_privilege('anon', p.oid, 'execute'),
               has_function_privilege('authenticated', p.oid, 'execute'),
               has_function_privilege('service_role', p.oid, 'execute')), '; '), 'missing')
        from pg_proc p where p.pronamespace = 'public'::regnamespace and p.proname = 'replace_demo_answers')),
 (26, 'papers.arxiv_id exists and only an arXiv ID fits in it',
     exists (select 1 from pg_constraint where conrelid = 'public.papers'::regclass and contype = 'c'
              and pg_get_constraintdef(oid) like '%arxiv_id%'),
     (select coalesce(string_agg(conname, ','), 'no check') from pg_constraint
       where conrelid = 'public.papers'::regclass and pg_get_constraintdef(oid) like '%arxiv_id%')),
 (27, 'the demo guards are on (the collection, and cited demo papers)',
     (select count(*) = 2 and bool_and(t.tgenabled = 'O') from pg_trigger t
       where t.tgname in ('collections_guard_demo', 'papers_guard_cited_demo')),
     (select coalesce(string_agg(tgname, ',' order by tgname), 'none') from pg_trigger
       where tgname in ('collections_guard_demo', 'papers_guard_cited_demo'))),
 (28, 'the site caps are 100 papers a month and 25 libraries, and their triggers are on',
     (select monthly_parse_cap = 100 and active_library_cap = 25 from private.quota_settings)
     and (select count(*) = 2 and bool_and(t.tgenabled = 'O') from pg_trigger t
           where t.tgrelid = 'public.papers'::regclass
             and t.tgname in ('papers_enforce_site_caps', 'papers_count_parse')),
     (select format('month=%s libraries=%s', monthly_parse_cap, active_library_cap)
        from private.quota_settings)),
 (29, 'the clean-up functions are for the service role only, and run as the caller',
     (select count(*) = 2 and not bool_or(p.prosecdef)
         and not bool_or(has_function_privilege('anon', p.oid, 'execute'))
         and not bool_or(has_function_privilege('authenticated', p.oid, 'execute'))
         and bool_and(has_function_privilege('service_role', p.oid, 'execute'))
        from pg_proc p where p.pronamespace = 'public'::regnamespace
         and p.proname in ('delete_stale_papers', 'orphaned_files')),
     (select coalesce(string_agg(p.proname, ',' order by p.proname), 'none') from pg_proc p
       where p.pronamespace = 'public'::regnamespace
         and p.proname in ('delete_stale_papers', 'orphaned_files'))),
 (30, 'the SECURITY DEFINER functions in private are exactly the eight known ones',
     (select array_agg(p.proname::text order by p.proname) from pg_proc p
       where p.pronamespace = 'private'::regnamespace and p.prosecdef)
     = array['can_read_collection', 'count_parse', 'enforce_site_caps', 'free_question_slot',
             'owns_collection', 'paper_collection', 'request_account_deletion', 'take_question_slot'],
     (select array_agg(p.proname::text order by p.proname)::text from pg_proc p
       where p.pronamespace = 'private'::regnamespace and p.prosecdef)),
 (31, 'the question slot: signed-in and demo sessions only, run as the caller',
     (select count(*) = 2 and not bool_or(p.prosecdef)
         and not bool_or(has_function_privilege('anon', p.oid, 'execute'))
         and bool_and(has_function_privilege('authenticated', p.oid, 'execute'))
        from pg_proc p where p.pronamespace = 'public'::regnamespace
         and p.proname in ('begin_question', 'end_question')),
     (select coalesce(string_agg(p.proname, ',' order by p.proname), 'none') from pg_proc p
       where p.pronamespace = 'public'::regnamespace
         and p.proname in ('begin_question', 'end_question'))),
 (32, 'each student: 40 papers processed a month, counted where no session can read',
     (select student_parse_cap = 40 from private.quota_settings)
     and not has_table_privilege('authenticated', 'private.parse_student_month', 'select')
     and not has_table_privilege('anon', 'private.parse_student_month', 'select'),
     (select format('student=%s', student_parse_cap) from private.quota_settings)),
 (33, 'the clean-up deletes saved questions and answers too',
     (select position('delete from public.messages' in p.prosrc) > 0 from pg_proc p
       where p.oid = 'public.delete_stale_papers(boolean)'::regprocedure),
     'delete_stale_papers'),
 (34, 'account deletion: a session asks only for itself, only the worker lists the requests',
     (select pronargs = 0 from pg_proc
       where oid = to_regprocedure('public.request_account_deletion()'))
     and not has_function_privilege('anon', 'public.request_account_deletion()', 'execute')
     and not has_function_privilege('authenticated', 'public.pending_account_deletions()', 'execute')
     and has_function_privilege('service_role', 'public.pending_account_deletions()', 'execute')
     and not has_table_privilege('authenticated', 'private.account_deletions', 'select'),
     'request_account_deletion'),
 (35, 'deleting an account needs a recent sign-in',
     (select prosrc like '%signed_in_recently()%' from pg_proc
       where oid = to_regprocedure('private.request_account_deletion()'))
     and (select prosrc like '%15 minutes%' and not prosecdef from pg_proc
       where oid = to_regprocedure('public.signed_in_recently()'))
     and not has_function_privilege('anon', 'public.signed_in_recently()', 'execute'),
     'signed_in_recently'),
 (36, 'the keyword half of hybrid_search matches any word, not every word',
     (select prosrc like '%plainto_tsquery%' and prosrc not like '%websearch_to_tsquery%'
         and not prosecdef
        from pg_proc where oid = to_regprocedure(
          'public.hybrid_search(text,extensions.vector,uuid,integer,integer,integer,uuid[],integer)')),
     'hybrid_search'),
 (37, 'hybrid_search breaks every tie by chunk id',
     (select prosrc like '%desc, e.id) as rank%' and prosrc like '%query_embedding, e.id) as rank%'
         and prosrc like '%f.rrf_score desc, f.chunk_id)%' and prosrc like '%r.rrf_score desc, r.chunk_id%'
         and prosrc like '%order by rank%'
        from pg_proc where oid = to_regprocedure(
          'public.hybrid_search(text,extensions.vector,uuid,integer,integer,integer,uuid[],integer)')),
     'hybrid_search')
) as t(n, name, ok, actual)
order by n;
