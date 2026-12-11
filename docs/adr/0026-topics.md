# 26. Topics: a topic is a collection

Date: 2026-12-11. Status: accepted. D40.

## Context

A student wants several libraries, with every question, @-mention and search staying inside one.
The demo wants several topics in place of D21's single fixed collection. The database already had
`collections`, and papers, search, mentions and saved questions already belong to one.

## Decisions

1. **A topic is a row in `collections`.** No new table, and search needed no change: it was
   already asked for one collection.
2. **R4's limits, the monthly caps and the 25-library cap stay per student.** They already count
   by owner, so more topics buy nothing extra.
3. **At most 10 topics, enforced in the database** by a trigger behind an advisory lock, because
   anyone signed in can insert through PostgREST without the API. `MAX_TOPICS` in `limits.py`
   and `topics.ts` are copies for wording; tests keep them equal.
4. **Row-level security decides which rows, column grants decide which columns.** A student can
   create a topic, change its name and delete it. `is_demo`, `slug`, `position` and `published`
   are not theirs to write. Anonymous sessions write nothing.
5. **The browser creates, renames and deletes topics itself**, with the visitor's own session.
   There is no API endpoint for it: the database already enforces every rule.
6. **The API takes an optional `topic_id`** on upload intents and questions. Left out, it means
   the student's oldest topic, or the first demo topic, so the previous web build keeps working
   during a release (D32). A topic the caller may not use gets `topic_not_found`, whether it
   exists or not, before anything is charged or stored.
7. **A demo topic is hidden until `published`**, so its papers can be processed and its answers
   reviewed on the live database before visitors see it. Hidden is enforced by the read rule on
   `collections` (published demo topics, or your own), and the papers rule reads through it, so
   an unpublished topic's papers and passages are unreadable too, not just left off the page.
   The two demo topics after the first are created by a migration, empty and unpublished: a demo
   collection cannot be deleted once it exists.
8. **Deleting a topic deletes its rows by cascade.** Its files are removed by the existing upload
   clean-up, which the web app calls straight after, with the daily clean-up as a backstop.
9. **The switcher is a native `<select>`**, which brings keyboard, screen reader and phone
   behaviour with it. The demo shows it only when two or more topics are published.

## Consequences

- A student with no topic gets "My papers" the first time the app opens. Existing libraries were
  renamed to it by the migration.
- A conversation on screen is cleared when the topic changes.
- Publishing demo answers replaces one topic's answers, not all of them.
- Every demo topic is protected by the same triggers as the first: it cannot be deleted.
