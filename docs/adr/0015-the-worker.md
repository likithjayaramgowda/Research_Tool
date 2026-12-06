# 15. The worker: woken by a poke, driven by a queue

Date: 2026-12-04
Status: Accepted for the code (slices 1.2 to 1.4). **Not yet running on Modal:** the owner has no
account yet, and Modal's billing guide says a payment method is required, which D2 forbids. See
"Open" below.

## Context
After upload a paper must be parsed, chunked and embedded. That takes up to a few minutes and needs
libraries too heavy for Vercel. The worker is the only component with the service-role key (D22).
Uploading already queues a job in `parse_jobs` (pgmq) in the same transaction (ADR 0014).

Goals: start within about 30 s of an upload; no idle cost beyond a small backstop; the API never
holds the service-role key; nobody without a secret can call the worker; a missed wake-up is caught.

## Decision

### Shape
The pipeline is plain Python (`worker/litlens_worker/`). It runs on a laptop against local Supabase
(`python -m litlens_worker.local`) and all its tests run that way. `app.py` is a thin Modal wrapper:

| Function | What | Size |
|---|---|---|
| `wake` | web endpoint; spawns `process_queue`; takes no input | small, scales to zero |
| `process_queue` | drains the queue | 4 CPU, 4 GB, **at most 2 containers**, 15 min timeout |
| `backstop` | every 10 min: if a job is waiting, spawn `process_queue` | 0.125 CPU, 256 MB |

### Waking
The API's complete step, after it moves a paper to `uploaded`, POSTs to `wake` with a **Modal
proxy-auth token pair** in two headers. Modal refuses other callers before our code runs. The poke
carries no data, and the pair opens only that endpoint: leaking it lets someone start an empty run,
nothing more. It never fails an upload (5 s limit, errors logged without values). The backstop
covers a failed poke, missing settings, a retry, a dead worker, and a user who completes an upload
by calling Supabase directly (no poke; up to 30 minutes' wait).

Rejected:
- **Database webhook or `pg_net` from the status trigger.** Catches direct callers too, but the
  Modal token would have to live in the database, and reading it from a trigger fired by a user's
  update would likely need a second `security definer` function (D22).
- **`pg_cron` calling Modal every 30 s:** the same secret problem, and constant calls.
- **A Modal schedule every 30 s:** about 86,000 container starts a month to find nothing.
- **A worker that waits on the queue:** pays for idle time all day.
- **The API running the job:** Vercel cannot hold Docling, and would need the service key.

### The queue
`pgmq` is not exposed over REST, so the migration adds four thin functions (read, done, retry,
waiting) and `replace_chunks`. All are `security invoker`, executable by `service_role` only.

- A job taken is hidden for 20 minutes, longer than a worker may live (15), so two workers never
  hold one.
- Success or a refusal (scanned, too long, encrypted, corrupt, too large, no text, missing file)
  removes the job. Refusals are final: trying again changes nothing.
- A fault returns the job after 60 s. The **third** failed attempt marks the paper
  `failed: processing_failed` and removes the job. A job read a fourth time (every earlier attempt
  died silently) is failed without being opened.
- If Docling raises, the pypdfium2 fallback gets the same attempt. On the last attempt Docling is
  skipped, in case it is what keeps killing the process.

### Safe to repeat, safe to delete
- `replace_chunks` locks the paper row, deletes its chunks and inserts the new ones in one
  transaction. Running a job twice cannot double them.
- The message is only a paper id. A deleted paper is skipped. Every status or progress write that
  matches no row stops the run, and `replace_chunks` refuses a missing paper, so a paper deleted
  mid-run leaves nothing behind.
- The downloaded size is checked against the declared size before parsing (open item 13).

### Parsing
Docling (layout and table models baked into the image; `HF_HUB_OFFLINE=1`; OCR off, since scans are
refused, R4). Fallback: PDFium's text layer plus layout rules, with no table detection.
Metadata (D20): a title, from Docling's first-page heading when it is clearly one, and a DOI only if
page 1 marks exactly one. Authors, year and venue are left empty: Docling does not report them.

### Embeddings
A new Edge Function, `embed` (gte-small, 384 dimensions). It accepts only the project's secret key.
The worker sends 4 chunks a request: locally, 8 or more hit the function's CPU limit. A 429, 5xx or
546 halves the batch and retries.

### Live progress
`papers` is in the `supabase_realtime` publication for **insert and update only**. Realtime checks
the subscriber's row-level security on those, so only the owner hears of a paper. It cannot check a
policy against a deleted row, so publishing deletes would tell every subscriber the id of every
deleted paper. The library instead re-reads every 10 s while any paper is unfinished.

## Cost (estimate, not measured on Modal)
List prices read 2026-12-04: $0.0000131 per CPU core per second, $0.00000222 per GiB per second.
`process_queue` at 4 cores and 6 GiB is about **$0.0000657 a second**.

| | Seconds billed | Cost |
|---|---|---|
| A typical paper (8 to 27 pages), cold start and 30 s idle included | 60 to 180 | $0.004 to $0.012 |
| A 45-page paper | about 200 | $0.013 |
| The backstop, a month (4,320 short runs) | about 5 each | about $0.05 |

The decision log's $0.004 a paper is at the low end. At $0.008, $5 of credit is about 600 papers.

### The image, tried in Docker
A copy of `parse_image`'s steps, built and run on the owner's laptop (8 threads) on 2026-12-04,
limited to 4 CPUs and 6 GB (the 2026-12-04 test; the deployed worker asks for 4 GB), with no network while parsing. Not Modal: its CPUs, start-up and image
loading will differ.

| | Result |
|---|---|
| Image size | 4.02 GB |
| 8-page paper, parse and chunk: first in the process / second | 20.4 s / 9.8 s |
| 27-page paper, parse and chunk | 119 s |
| Peak memory | 2.2 GB (6 GB was asked for in the test; the deployed worker asks for 4 GB) |

Memory is billed too, so 4 GB instead of 6 would cut the rate by about 7%. Left at 6 until real
runs show the peak for a 60-page paper.

## Consequences
- A retry usually waits for the backstop (up to 10 min), because the container that failed has
  exited by the time the job is visible again.
- A killed container leaves the paper showing its last stage for up to 20 to 30 minutes.
- A very large paper started late in a run could meet the 15-minute timeout; it then retries.
- The worker does not yet sweep files nobody will come back for (ADR 0014).

## Open
Where the worker runs, if Modal cannot be used without a card. The pipeline does not depend on
Modal; only `app.py` and `api/app/wake.py` do.
