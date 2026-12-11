-- Publishing demo answers in one transaction, and papers.arxiv_id.
begin;
select plan(11);

select ok(
  not has_function_privilege('anon', 'public.replace_demo_answers(jsonb, uuid)', 'execute'),
  'no session-less caller may publish');
select ok(
  not has_function_privilege('authenticated', 'public.replace_demo_answers(jsonb, uuid)', 'execute'),
  'no signed-in or anonymous session may publish');
select ok(
  has_function_privilege('service_role', 'public.replace_demo_answers(jsonb, uuid)', 'execute'),
  'the worker may publish');

select is(
  public.replace_demo_answers('[
    {"position": 1, "question": "One?", "answer": [], "model": "m", "prompt_version": "p"},
    {"position": 2, "question": "Two?", "answer": [], "model": "m", "prompt_version": "p"}
  ]'),
  2, 'it says how many it added');
select results_eq(
  'select question from public.demo_answers order by position',
  $$ values ('One?'), ('Two?') $$, 'the new set replaces the old one');

select throws_ok(
  $$ select public.replace_demo_answers('[
    {"position": 1, "question": "Three?", "answer": [], "model": "m", "prompt_version": "p"},
    {"position": 2, "question": "Three?", "answer": [], "model": "m", "prompt_version": "p"}
  ]') $$,
  '23505', null, 'a set with a bad row is refused');
select results_eq(
  'select question from public.demo_answers order by position',
  $$ values ('One?'), ('Two?') $$, 'and the old set is still all there');

select is(public.replace_demo_answers('[]'), 0, 'an empty set removes them');
select is_empty('select 1 from public.demo_answers', 'none are left');

select throws_ok(
  $$ update public.papers set arxiv_id = '2309.15217v2' $$,
  '23514', null, 'an arXiv ID has no version');
select lives_ok(
  $$ update public.papers set arxiv_id = case when id::text < '8' then '2309.15217'
       else 'math.GT/0309136' end $$,
  'both forms of arXiv ID are accepted');

select * from finish();
rollback;
