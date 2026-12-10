-- Slice 2.7 follow-up (D39 g and h, ADR 0025).
--
--   g. each student can have at most 40 papers processed a month, so one account cannot spend
--      the whole site's 100;
--   h. the 30-day clean-up also deletes saved questions and answers, which quote the papers.
--      The account and its library stay.
--
-- ADDITIVE (D32): one column with a default, one table, and three functions replaced with the
-- same arguments, so their grants and triggers stay. The code deployed before this keeps working.

-- Tunable like the other caps:
--   update private.quota_settings set student_parse_cap = 50;
alter table private.quota_settings
  add column student_parse_cap integer not null default 40 check (student_parse_cap >= 0);

-- How many papers each student sent for processing in each month (UTC). Like parse_month, it
-- only goes up: deleting a paper does not give back the worker time it used.
create table private.parse_student_month (
  user_id uuid not null references auth.users (id) on delete cascade,
  month   date not null,
  papers  integer not null check (papers >= 0),
  primary key (user_id, month)
);
alter table private.parse_student_month enable row level security;
revoke all on private.parse_student_month from public, anon, authenticated;


-- As before, with the student's own limit added.
create or replace function private.enforce_site_caps()
returns trigger
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  student  uuid;
  settings private.quota_settings;
begin
  select c.owner_id into student from public.collections c where c.id = new.collection_id;
  if student is null or student is distinct from private.signed_in_uid() then
    return new;
  end if;
  select * into settings from private.quota_settings;

  -- The student's own limit first: it is the one they can do something about knowing.
  if coalesce((select s.papers from private.parse_student_month s
                where s.user_id = student
                  and s.month = date_trunc('month', now() at time zone 'utc')::date), 0)
     >= settings.student_parse_cap then
    raise exception 'student_limit_reached' using errcode = 'PT409';
  end if;

  if coalesce((select m.papers from private.parse_month m
                where m.month = date_trunc('month', now() at time zone 'utc')::date), 0)
     >= settings.monthly_parse_cap then
    raise exception 'processing_full' using errcode = 'PT409';
  end if;

  -- A library that already holds a paper is one of the 25 and may add more. Only a first paper
  -- takes a new place, and first papers queue behind one lock, so two students cannot both
  -- take the last place.
  if not exists (select 1 from public.papers p
                   join public.collections c on c.id = p.collection_id
                  where c.owner_id = student) then
    perform pg_advisory_xact_lock(hashtextextended('litlens.libraries', 0));
    if (select count(distinct c.owner_id) from public.papers p
          join public.collections c on c.id = p.collection_id
         where c.owner_id <> student)
       >= settings.active_library_cap then
      raise exception 'libraries_full' using errcode = 'PT409';
    end if;
  end if;
  return new;
end;
$$;


-- As before, counting the student as well as the site.
create or replace function private.count_parse()
returns trigger
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  student uuid;
  counted integer;
begin
  select c.owner_id into student from public.collections c where c.id = new.collection_id;
  if student is distinct from private.signed_in_uid() then
    return new;  -- the worker, or the owner's own scripts: not a student's upload
  end if;

  -- The student's place, then the site's. Each is one statement that locks its row and re-reads
  -- it, and a refusal by either undoes both.
  insert into private.parse_student_month as m (user_id, month, papers)
  select student, date_trunc('month', now() at time zone 'utc')::date, 1
    from private.quota_settings s
   where s.student_parse_cap >= 1
  on conflict (user_id, month) do update
    set papers = m.papers + 1
    where m.papers < (select s.student_parse_cap from private.quota_settings s)
  returning m.papers into counted;
  if counted is null then
    raise exception 'student_limit_reached' using errcode = 'PT409';
  end if;

  counted := null;
  insert into private.parse_month as m (month, papers)
  select date_trunc('month', now() at time zone 'utc')::date, 1
    from private.quota_settings s
   where s.monthly_parse_cap >= 1
  on conflict (month) do update
    set papers = m.papers + 1
    where m.papers < (select s.monthly_parse_cap from private.quota_settings s)
  returning m.papers into counted;
  if counted is null then
    raise exception 'processing_full' using errcode = 'PT409';
  end if;
  return new;
end;
$$;


-- As before, also deleting saved questions and answers.
create or replace function public.delete_stale_papers(dry_run boolean default false)
returns jsonb
language plpgsql
volatile
security invoker
set search_path = ''
as $$
declare
  cutoff    constant timestamptz := now() - interval '30 days';
  doomed    uuid[];
  libraries integer;
  passages  integer;
  saved     uuid[];
begin
  -- Locked until the end, so a student who comes back this very moment waits.
  perform 1 from public.profiles o where o.last_active_at < cutoff for update;

  select coalesce(array_agg(p.id), '{}')
    into doomed
    from public.papers p
    join public.collections c on c.id = p.collection_id
    join public.profiles o on o.id = c.owner_id
   where not c.is_demo            -- never the demo, whatever else is true of it
     and o.last_active_at < cutoff;

  -- Saved questions and answers quote the papers, so they go too, including those of a student
  -- whose papers were already gone.
  select coalesce(array_agg(m.id), '{}')
    into saved
    from public.messages m
    join public.collections c on c.id = m.collection_id
    join public.profiles o on o.id = c.owner_id
   where not c.is_demo
     and o.last_active_at < cutoff;

  select count(distinct t.collection_id)
    into libraries
    from (select p.collection_id from public.papers p where p.id = any(doomed)
          union all
          select m.collection_id from public.messages m where m.id = any(saved)) t;

  select count(*) into passages from public.chunks k where k.paper_id = any(doomed);

  if not dry_run then
    delete from public.messages m where m.id = any(saved);
    delete from public.papers p where p.id = any(doomed);
  end if;
  return jsonb_build_object('libraries', libraries, 'papers', cardinality(doomed),
    'chunks', passages, 'messages', cardinality(saved));
end;
$$;
