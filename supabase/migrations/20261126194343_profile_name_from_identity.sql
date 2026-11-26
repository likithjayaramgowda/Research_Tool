-- Slice 0.4: name the profile of an anonymous demo session that signs in with Google.
--
-- The web app turns a demo session into a Google account with supabase.auth.linkIdentity, which
-- keeps the same user id. The on_auth_user_upgraded trigger (slice 0.3) does fire then: GoTrue
-- v2.198.0 sets is_anonymous = false with an UPDATE of that one column. But on this path GoTrue
-- puts Google's name only on the new auth.identities row and never copies it into the user's
-- raw_user_meta_data (it does that only for brand-new users), so the profile was created with no
-- display name.
--
-- The identity is inserted earlier in the same transaction, so the trigger can read it. User
-- metadata still wins when it has a name (a fresh Google sign-up, or an upgrade by email).
--
-- Same function, same name, still the only trigger-side SECURITY DEFINER function: the pgTAP
-- check that lists every SECURITY DEFINER function in public is unchanged (D22).

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  name text;
begin
  if coalesce(new.is_anonymous, false) then
    return new;
  end if;

  name := coalesce(
    nullif(trim(new.raw_user_meta_data ->> 'full_name'), ''),
    nullif(trim(new.raw_user_meta_data ->> 'name'), ''),
    -- The newest of this user's own identities that carries a name.
    (select coalesce(nullif(trim(i.identity_data ->> 'full_name'), ''),
                     nullif(trim(i.identity_data ->> 'name'), ''))
       from auth.identities i
      where i.user_id = new.id
        and coalesce(nullif(trim(i.identity_data ->> 'full_name'), ''),
                     nullif(trim(i.identity_data ->> 'name'), '')) is not null
      order by i.created_at desc
      limit 1)
  );

  insert into public.profiles (id, display_name)
  values (new.id, name)
  on conflict (id) do nothing;
  return new;
end;
$$;

revoke execute on function public.handle_new_user() from public, anon, authenticated;
