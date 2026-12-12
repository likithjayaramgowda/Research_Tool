# 27. Delete my account: asked for in the database, done by the worker

Date: 2026-12-12. Status: accepted. Slice 4.4 (R14).

## Context

Deleting an auth user needs the service-role key, which only the worker holds (D22). The worker's
wake endpoint takes nothing from the caller but the name of a job.

## Decisions

1. **The request is a row, written with the student's own token.** `request_account_deletion()`
   takes no argument, so the only account anyone can ask for is their own. It goes through a
   `security definer` function in `private`, the eighth there. Demo sessions are refused.
2. **The worker reads the requests and does the deleting**: topics first (the database cascades to
   papers, passages, saved questions and answers), then the files in the student's folder, then the
   auth user (which cascades to the profile, the usage rows and the request). Every step is safe to
   repeat and the request outlives all but the last, so the thirty-minute backstop finishes a run
   that stopped half-way.
3. **The page says "deleted" only when Auth says there is no such user.** The browser waits up to a
   minute for that. Otherwise it says the deletion is on its way.
4. **Download my data is built in the browser** under row-level security, so it needs no new
   endpoint and no privilege, and is not bound by the size limit of a serverless reply.

5. **The sign-in must be from the last 15 minutes** (added the same day, owner's decision). It is
   read from the token's `amr` claim, which keeps the time of the sign-in itself, so refreshing a
   token does not count. The rule is one function, `signed_in_recently()`, which the request
   enforces and the dialog asks first. Google is not forced to ask for a password again: a browser
   still signed in to Google can re-authenticate with one choice of account.

## Consequences

- There is no undo and no grace period.
- If the worker's monthly credit is spent, a request waits until it can run again.
- A signed upload URL issued just before deletion keeps working for up to two hours; a file that
  arrives that way has no paper and is removed by the daily clean-up.
- An access token stays valid for up to an hour after its user is gone. It can read the demo and
  cannot write anything that needs the user's row.
- Logs and backups at Supabase, Vercel, Modal, Cloudflare and Groq are not touched.
