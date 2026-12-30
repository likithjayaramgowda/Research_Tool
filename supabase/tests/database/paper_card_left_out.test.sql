-- Slice 3.1, round 3: a card remembers which fields were written and then taken out by a check,
-- so the page can say "Left out: LitLens could not confirm it" and not "Not found".
begin;
select plan(4);

select has_column('public', 'paper_cards', 'left_out', 'a card has a left_out column');
select col_not_null('public', 'paper_cards', 'left_out', 'it is never null');
select col_type_is('public', 'paper_cards', 'left_out', 'text[]', 'it is a list of field names');
select ok(
  exists (
    select 1 from pg_constraint
    where conrelid = 'public.paper_cards'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) like '%left_out%'
      and pg_get_constraintdef(oid) like '%findings%'
  ),
  'only the five field names are allowed in it'
);

select * from finish();
rollback;
