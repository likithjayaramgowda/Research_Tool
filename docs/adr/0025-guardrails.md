# 25. Guardrails: caps, clean-up, one question at a time, and a demo that cannot be deleted

Date: 2026-12-10. Status: accepted. Slice 2.7 (D39).

## Context

Sign-up is open and everything runs on free tiers (R13). The worker's credit reads about 140
papers a month, the database holds about 26 full libraries, uploads promise a 30-day deletion
(D9) that did not exist yet, and nothing stopped the service role deleting the demo.

## Decisions

1. **100 papers a month, counted when a paper is queued for the worker**, because that is what
   costs money. The upload intent also refuses once the month is full, so nothing is stored. A
   paper added just before the month filled is refused at completion and removed. Deleting a
   paper gives nothing back.
   **Each student gets at most 40 of them** (added 2026-12-10), counted and refused the same
   way, so one account cannot spend the month by uploading, deleting and uploading again.
2. **25 libraries may hold papers.** Only a library's first paper takes a place; emptying a
   library frees it. First papers queue behind one lock, so two cannot take the last place.
3. **One question in flight per user.** The API takes a slot before charging and gives it back
   when the model finishes or anything fails. A slot expires after two minutes. Freeing it needs
   a token only the API holds.
4. **These live in the database, as `security definer` functions in the `private` schema**,
   because they count or keep things the caller may not see. `record_usage` is still the only
   one the API can reach in `public` (D22). A test now lists the private ones as well. None takes
   a user id.
5. **The demo guard is two triggers**, which apply to the service role, unlike row-level
   security. The demo collection cannot be deleted or stop being the demo; a demo paper cited by
   a published answer cannot be deleted or moved out.
6. **The clean-up runs in the worker**, the only component with the service-role key. The
   existing daily Vercel cron calls the worker's wake endpoint with `?daily=true`. The API can
   ask for a run; it cannot say what is deleted.
7. **What it deletes:** papers (and their passages) and saved questions and answers, which quote
   them, of accounts not seen for more than 30 days (messages added 2026-12-10), keeping the
   account and its library; then every stored file no paper points at,
   which also catches a run that failed half-way; then anonymous sessions unused for more than 7
   days, through Auth's admin API, since the service role cannot touch `auth.users` with SQL.
8. **A demo session's visits are recorded** as an all-zero `usage_daily` row, so reading the demo
   counts as using it (D25). Before this, the only trace was a question asked.
9. **Only counts are logged.**

## Consequences

- The caps are tunable with `update private.quota_settings`. No count of places left is shown
  anywhere. The 40 is written into the refusal text (`api/app/errors.py` and the web's
  `messages.ts`), so changing the number means changing both sentences.
- `gap_checks` rows are not deleted by the clean-up. Nothing writes them yet; slice 3.4 has to
  decide whether they go too.
- To remove a demo paper that an answer cites, publish new answers first.
- If the daily poke fails, nothing is deleted that day; the next run catches up.
- A student whose clean-up has run finds an empty library, and no message saying why.

## Rejected

- Counting papers rows for the monthly cap: deleting and re-uploading would reset it.
- A scheduled Modal function for the clean-up: it works, but the one daily schedule is Vercel's,
  and its logs show whether the run was asked for.
- Giving the API the service-role key (D22).
