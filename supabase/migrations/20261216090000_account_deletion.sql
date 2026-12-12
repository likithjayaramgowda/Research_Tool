-- Slice 4.4: "Delete my account" (R14).
--
-- The web never deletes an account itself: that needs the service-role key, which only the worker
-- holds (D22). Instead the student records that they want to go, with their own token, and the
-- worker does the deleting. The request is a row that stays until the account itself is gone, so
-- a run that stops half-way is simply run again.
--
-- ADDITIVE (D32): one table and two functions. The code deployed before this keeps working.

create table private.account_deletions (
  -- Deleting the auth user removes the request with it: nothing else has to tidy up.
  user_id       uuid primary key references auth.users (id) on delete cascade,
  requested_at  timestamptz not null default now()
);
alter table private.account_deletions enable row level security;
revoke all on private.account_deletions from public, anon, authenticated;

-- Takes NO argument: the only account anyone can ask to delete is their own. A demo session is
-- refused (signed_in_uid() is NULL for it). security definer (D22) because no session may write
-- the table directly; it is in `private`, which the REST API does not expose.
create function private.request_account_deletion()
returns void
language plpgsql
volatile
security definer
set search_path = ''
as $$
declare
  caller uuid := private.signed_in_uid();
begin
  if caller is null then
    raise exception 'only a signed-in account can be deleted' using errcode = '42501';
  end if;
  insert into private.account_deletions (user_id) values (caller) on conflict do nothing;
end;
$$;
revoke execute on function private.request_account_deletion() from public, anon;
grant execute on function private.request_account_deletion() to authenticated;

-- The door the REST API can see. It runs as the caller.
create function public.request_account_deletion()
returns void
language sql
volatile
security invoker
set search_path = ''
as $$ select private.request_account_deletion() $$;
revoke execute on function public.request_account_deletion() from public, anon;
grant execute on function public.request_account_deletion() to authenticated;

-- What the worker has still to do, oldest first. For the service role only, and it runs as the
-- caller, so it needs to be let into the schema and the table.
grant usage on schema private to service_role;
grant select on private.account_deletions to service_role;

create function public.pending_account_deletions()
returns setof uuid
language sql
stable
security invoker
set search_path = ''
as $$ select d.user_id from private.account_deletions d order by d.requested_at, d.user_id $$;
revoke execute on function public.pending_account_deletions() from public, anon, authenticated;
grant execute on function public.pending_account_deletions() to service_role;
