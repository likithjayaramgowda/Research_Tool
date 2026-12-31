-- Slice 3.1, round 4: a card says who checked it besides the model that wrote it: nobody ('none'),
-- a second model ('model') or the owner ('person', the demo cards).
begin;
select plan(5);

select has_column('public', 'paper_cards', 'checked', 'a card has a checked column');
select col_not_null('public', 'paper_cards', 'checked', 'it is never null');
select col_default_is('public', 'paper_cards', 'checked', 'none', 'a card is unchecked until said');
select ok(
  exists (
    select 1 from pg_constraint
    where conrelid = 'public.paper_cards'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) like '%checked%'
      and pg_get_constraintdef(oid) like '%person%'
      and pg_get_constraintdef(oid) like '%model%'
  ),
  'only none, model and person are allowed'
);
select is(
  (select paper_card_weight from private.quota_settings limit 1),
  2,
  'a card still weighs two questions (about 8.3K tokens against about 5K)'
);

select * from finish();
rollback;
