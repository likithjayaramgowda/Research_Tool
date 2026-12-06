-- Where metadata came from: the column exists, starts empty, takes only an object, and a
-- student cannot write it (D31 lets them change `title` only).
begin;
create extension if not exists pgtap with schema extensions;
select plan(5);

select has_column('public', 'papers', 'metadata_sources', 'papers records where metadata came from');
select col_default_is('public', 'papers', 'metadata_sources', '{}'::jsonb,
                      'it starts as an empty object');
select col_not_null('public', 'papers', 'metadata_sources', 'it is never null');
select is(has_column_privilege('authenticated', 'public.papers', 'metadata_sources', 'update'),
          false, 'a student cannot write it');
select throws_ok(
  $$ update public.papers set metadata_sources = '[]'::jsonb where id = (select id from public.papers limit 1) $$,
  '23514', null, 'a list is refused: it must be an object');

select * from finish();
rollback;
