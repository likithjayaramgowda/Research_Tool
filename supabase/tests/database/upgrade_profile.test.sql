-- An anonymous demo session that signs in with Google gets a profile, named (slice 0.4).
--
-- The web app upgrades a demo session with supabase.auth.linkIdentity, so the user keeps its id.
-- What GoTrue (v2.198.0, internal/api/identity.go linkIdentityToUser) does to the database then,
-- in one transaction:
--   1. inserts an auth.identities row whose identity_data holds Google's full_name and email;
--   2. if the user has no email yet, sets it (UpdateOnly "email") and confirms it;
--   3. UpdateOnly(user, "is_anonymous"): an UPDATE that sets is_anonymous = false and nothing else.
-- It never copies the name into raw_user_meta_data on this path (it only does for brand-new
-- users), so the profile trigger must look for the name on the identity. These tests replay
-- those exact statements; the real Google round trip cannot run in CI.
begin;
-- Same search_path as the local postgres role, for this transaction only: a hosted session
-- lacks `extensions`, where pgTAP's plan() lives (found by the first --remote run, slice 0.5b).
set local search_path = "$user", public, extensions;
create extension if not exists pgtap with schema extensions;
select plan(9);

-- A demo visitor (D21: no profile).
insert into auth.users (id, is_anonymous, raw_user_meta_data) values
  ('b0000000-0000-0000-0000-000000000001', true, '{}');

select is(
  (select count(*) from public.profiles where id = 'b0000000-0000-0000-0000-000000000001')::int,
  0,
  'an anonymous session has no profile'
);

-- GoTrue's link transaction, statement by statement.
insert into auth.identities (provider_id, user_id, provider, identity_data, created_at, updated_at)
values ('google-sub-1', 'b0000000-0000-0000-0000-000000000001', 'google',
        '{"sub": "google-sub-1", "email": "ada@example.com", "email_verified": true,
          "full_name": "Ada Lovelace", "name": "Ada Lovelace"}', now(), now());
update auth.users set email = 'ada@example.com'
  where id = 'b0000000-0000-0000-0000-000000000001';
update auth.users set is_anonymous = false
  where id = 'b0000000-0000-0000-0000-000000000001';

select is(
  (select count(*) from public.profiles where id = 'b0000000-0000-0000-0000-000000000001')::int,
  1,
  'linking Google creates the profile, for the same user id'
);
select is(
  (select display_name from public.profiles where id = 'b0000000-0000-0000-0000-000000000001'),
  'Ada Lovelace',
  'the profile is named from the Google identity, since GoTrue leaves user metadata empty here'
);

-- A later, unrelated update of is_anonymous must not fail or duplicate anything.
update auth.users set is_anonymous = false
  where id = 'b0000000-0000-0000-0000-000000000001';
select is(
  (select count(*) from public.profiles where id = 'b0000000-0000-0000-0000-000000000001')::int,
  1,
  'running the trigger again changes nothing'
);

-- An identity that only has `name` (some Google accounts send no full_name).
insert into auth.users (id, is_anonymous, raw_user_meta_data) values
  ('b0000000-0000-0000-0000-000000000002', true, '{}');
insert into auth.identities (provider_id, user_id, provider, identity_data, created_at, updated_at)
values ('google-sub-2', 'b0000000-0000-0000-0000-000000000002', 'google',
        '{"sub": "google-sub-2", "name": "Grace"}', now(), now());
update auth.users set is_anonymous = false
  where id = 'b0000000-0000-0000-0000-000000000002';
select is(
  (select display_name from public.profiles where id = 'b0000000-0000-0000-0000-000000000002'),
  'Grace',
  'falls back to the identity''s `name`'
);

-- No name anywhere: the profile is still created, just unnamed. Never fail the sign-in.
insert into auth.users (id, is_anonymous, raw_user_meta_data) values
  ('b0000000-0000-0000-0000-000000000003', true, '{}');
update auth.users set is_anonymous = false
  where id = 'b0000000-0000-0000-0000-000000000003';
select ok(
  exists (select 1 from public.profiles
          where id = 'b0000000-0000-0000-0000-000000000003' and display_name is null),
  'with no name anywhere, the profile exists with no display name'
);

-- A brand-new Google user: GoTrue copies the identity into user metadata, which wins.
insert into auth.users (id, is_anonymous, raw_user_meta_data) values
  ('b0000000-0000-0000-0000-000000000004', false, '{"full_name": "Katherine Johnson"}');
select is(
  (select display_name from public.profiles where id = 'b0000000-0000-0000-0000-000000000004'),
  'Katherine Johnson',
  'a fresh sign-up is still named from user metadata'
);

-- Upgrading by email (the path the isolation tests drive through real Auth) sets metadata.
insert into auth.users (id, is_anonymous, raw_user_meta_data) values
  ('b0000000-0000-0000-0000-000000000005', true, '{}');
update auth.users set is_anonymous = false, raw_user_meta_data = '{"full_name": "Mary Jackson"}'
  where id = 'b0000000-0000-0000-0000-000000000005';
select is(
  (select display_name from public.profiles where id = 'b0000000-0000-0000-0000-000000000005'),
  'Mary Jackson',
  'metadata set in the same update is used first'
);

-- Another user's identity is never used.
insert into auth.users (id, is_anonymous, raw_user_meta_data) values
  ('b0000000-0000-0000-0000-000000000006', true, '{}');
update auth.users set is_anonymous = false
  where id = 'b0000000-0000-0000-0000-000000000006';
select ok(
  (select display_name from public.profiles where id = 'b0000000-0000-0000-0000-000000000006')
    is null,
  'only the user''s own identities are read'
);

select * from finish();
rollback;
