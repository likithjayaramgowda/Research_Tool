-- Slice 4.4 follow-up: deleting an account needs a sign-in within the last 15 minutes, so that a
-- browser left signed in is not enough to erase everything.
--
-- ADDITIVE (D32): one new function, and one replaced with the same arguments. The code deployed
-- before this keeps working; it only reports a refusal for an older sign-in as a failure.

-- Has this session's owner actually signed in during the last 15 minutes? Read from the token's
-- `amr` claim, which keeps the time of the sign-in itself: refreshing a token does not move it.
-- Anything unreadable counts as no. It runs as the caller and reads only their own token, so the
-- web app asks it too, before showing the confirmation, and never has to trust the device's clock.
create function public.signed_in_recently()
returns boolean
language sql
stable
security invoker
set search_path = ''
as $$
  select coalesce(
    max((m ->> 'timestamp')::bigint) >= extract(epoch from now() - interval '15 minutes'),
    false
  )
  from jsonb_array_elements(coalesce(auth.jwt() -> 'amr', '[]'::jsonb)) as m
  where coalesce(m ->> 'method', '') not in ('', 'anonymous', 'token_refresh')
$$;
revoke execute on function public.signed_in_recently() from public, anon;
grant execute on function public.signed_in_recently() to authenticated;

create or replace function private.request_account_deletion()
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
  if not public.signed_in_recently() then
    raise exception 'sign_in_again' using errcode = 'PT403';
  end if;
  insert into private.account_deletions (user_id) values (caller) on conflict do nothing;
end;
$$;
