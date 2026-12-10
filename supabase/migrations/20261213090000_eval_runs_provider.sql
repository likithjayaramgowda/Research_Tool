-- Every eval run names its provider, as well as its model and prompt version (D24d, open item 7).
-- The same model name can be served by more than one provider, with different results.
--
-- Additive, so it can go to production before the code that writes it (D32). The default fills
-- any row that already exists and is then dropped: a new run must say which provider it used.
alter table public.eval_runs add column provider text not null default 'groq';
alter table public.eval_runs alter column provider drop default;
