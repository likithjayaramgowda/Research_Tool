-- The two new demo topics (D40, checkpoint 1), created EMPTY and NOT PUBLISHED.
--
-- A demo collection cannot be deleted once it exists (the guard from slice 2.7), and the people
-- who will use /demo should never see a topic with no papers or unreviewed answers. So these
-- are rows with fixed ids, as the first demo collection was, and `published` stays false until
-- the owner has read the answers and flips it (docs/deploy.md section 9).
--
-- ADDITIVE (D32): two rows. Nothing deployed before this reads an unpublished topic.
insert into public.collections (id, owner_id, is_demo, name, slug, position, published)
values
  ('00000000-0000-0000-0000-0000000000e1', null, true, 'Exoplanet atmospheres', 'exoplanets', 2, false),
  ('00000000-0000-0000-0000-0000000000e2', null, true, 'Remote work',           'remote-work', 3, false)
on conflict (id) do nothing;


-- Hidden means hidden. The read rule said "demo or yours", so a topic still being filled would
-- have been readable by anyone with a session, papers and all (the papers rule reads through
-- this one). Now only PUBLISHED demo topics are readable; the owner and the worker see the rest.
-- The two flags can only both be true together on a demo row (collections_topic_fields_are_the_
-- demos), so this adds nothing to the student rows' rule.
drop policy "collections: owner or demo reads" on public.collections;
create policy "collections: owner or published demo reads" on public.collections
  for select to authenticated
  using ((is_demo and published) or owner_id = (select private.signed_in_uid()));
