# 14. Uploading: intent, signed URL, direct upload, complete

Date: 2026-12-04
Status: Accepted (slice 1.1). Amends D31 and the storage policies from slice 0.3, and enforces
R4 in the database as well as at upload intent. The owner approved each of those on 2026-12-04.

## Context
Students upload PDFs (R4: 20 MiB a file, 50 MiB and 30 papers a student). Vercel limits a
request body to about 4.5 MB, so a file cannot pass through the API. The API is internet-facing
and holds neither the service-role key nor the JWT secret (D22, D28). Anonymous demo sessions may
not upload (D8). The demo papers are shared by everyone and read-only (D31).

Anyone signed in can also call Supabase's REST and Storage APIs directly with their own token, so
a rule that only our API checks is not a rule.

## Decision

### The flow
1. **Intent**, `POST /api/v1/uploads/intent`. The API refuses anonymous sessions, checks the file
   and the library, inserts the `papers` row as `uploading` with the user's token, and asks
   Storage, with the same token, for a signed upload URL for `<user id>/<paper id>.pdf`.
2. **Upload.** The browser PUTs the bytes straight to Storage.
3. **Complete**, `POST /api/v1/uploads/{paper id}/complete`. The API checks the object exists and
   moves the paper to `uploaded`. The database queues a parse job in the same transaction.

A signed upload URL works with only the user's JWT and the Storage policies, so no privileged key
was needed.

### Where each rule is enforced
| Rule | API (readable answer) | Database or Storage (cannot be skipped) |
|---|---|---|
| Not anonymous | yes | `papers` policies use `private.signed_in_uid()` |
| PDF, 20 MiB a file | yes | bucket: type and size (D30) |
| 30 papers, 50 MiB | yes | insert trigger `papers_enforce_upload_limits` |
| A new row starts empty, at the right path | n/a | restrictive insert policy |
| A file only for a waiting paper, never overwritten | n/a | Storage insert policy; no update policy |
| Status: only `uploading` to `uploaded`, only if the file exists | yes | trigger `papers_guard_status` |
| One parse job per uploaded paper | n/a | trigger `papers_queue_parse_job`, queue RLS |

None of these functions is `security definer`. They run as the caller. `record_usage` (ADR 0008)
is still the only privileged function.

### Races
Two requests near a limit would both pass a "count, then insert" check. The insert trigger takes a
per-student advisory lock before counting, so a second insert waits for the first to commit and
then counts it. Other students are not held up. A test starts 10 concurrent inserts from
28 papers (2 succeed) and from 40 MiB with 5 MiB files (2 succeed).

R4 said the limits would not be database constraints, so that an oversized paper fails with a
readable status. The trigger keeps that property: it raises the same codes the API uses, and
PostgREST answers 409.

### Status and the queue
D31 let a user change only `title`. Completing an upload needs one status change with only the
user's token, so `status` is granted too, and a trigger refuses every change by an API role except
that single step. The queue is pgmq (`parse_jobs`). `pgmq.send` runs as the caller, so the caller
has insert rights on the queue table, limited by row-level security to their own uploaded paper.
The `pgmq` schema is not exposed through the REST API.

### Delete order
**Row first, then file.** If the second step fails, a file is left with no row. Nothing points at
it, and it is safe to remove, because Storage accepts a file only for an existing waiting row. The
API removes such strays when the user next loads the library, uploads or deletes. It lists files
before rows, so an upload in progress is never mistaken for a stray.

Rejected: file first. A failure would leave a paper on screen whose file is gone.

## Alternatives rejected
- **Upload through the API:** Vercel's body limit.
- **Service-role key in the API** to create URLs or queue jobs: not needed, and forbidden (D22).
- **A second `security definer` function** for limits, completion or queueing: not needed.
- **Limits checked only in the API:** raceable, and skippable through PostgREST.

## Consequences and known gaps
- **The declared size is the browser's word.** The 50 MiB total is counted from it. *Narrowed in
  slice 1.2 (open item 13):* the complete step compares it with the stored object and removes an
  oversized file, the status trigger refuses the step for anyone who skips the API, and the worker
  checks the downloaded bytes again. What remains: a user who skips the API can park an oversized
  file in a paper left "uploading" until their next library load sweeps it, and one who never
  returns leaves it there, up to 30 files of 20 MiB.
- **A signed URL outlives its row.** Storage checks the policy when the URL is issued, not when it
  is used, so for two hours a URL for a deleted paper still accepts a file. It becomes a stray and
  is removed on the user's next visit. A user who never returns leaves it; the worker should sweep.
- **A queued job may point at a deleted paper.** The worker must read the row and not trust the
  message.
- **Abandoned `uploading` rows count against the limits** until removed (the browser removes the
  row itself when a transfer fails). *Since slice 1.2 (open item 14)* the sweep removes the user's
  rows still `uploading` 2 h 10 min after they were created, with any file, and the database dates
  a user's new row itself so the sweep cannot be dodged.
- **The screen states the 30-day deletion (D9)** although that clean-up is not built until 2.7.
- Two simultaneous first-ever uploads can create two collections. The limits are counted per
  student, so this changes nothing a user can see.
- Locally and in CI, `next.config.ts` proxies `/api` to a local API (`LOCAL_API_URL`, default
  `http://127.0.0.1:8000`). On Vercel the rewrite is off; `vercel.json` routes `/api` (ADR 0013).
