-- D24d: an eval run says which provider served the model.
begin;
select plan(5);

select col_type_is('public', 'eval_runs', 'provider', 'text', 'eval_runs has a provider');
select col_not_null('public', 'eval_runs', 'provider', 'the provider is required');
select col_hasnt_default('public', 'eval_runs', 'provider', 'the provider is never assumed');

select throws_ok(
  $$ insert into public.eval_runs (git_sha, dataset, model, prompt_version, metrics)
     values ('abc', 'golden', 'm', 'answer@4', '{}') $$,
  '23502', null, 'a run without a provider is refused');
select lives_ok(
  $$ insert into public.eval_runs (git_sha, dataset, provider, model, prompt_version, metrics)
     values ('abc', 'golden', 'groq', 'm', 'answer@4', '{}') $$,
  'a run with one is kept');

select * from finish();
rollback;
