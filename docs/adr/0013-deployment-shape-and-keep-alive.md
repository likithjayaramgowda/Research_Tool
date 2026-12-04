# 13. Deployment shape and the keep-alive cron

Date: 2026-12-01
Status: Accepted (slice 0.5); both points left open at the first deploy are confirmed (see below)

## Context
D26 puts the web app and the API in one Vercel project using Vercel Services, so both are on one
origin: no CORS, and Supabase's auth cookies are never cross-site. R12 needs a daily job so the
free Supabase project is never paused for 7 idle days. D22 forbids the API from holding the
service-role key, and D2 forbids anything that could bill.

## Decision
- **`vercel.json` at the repo root** declares two services: `web` (root `apps/web/`, Next.js)
  and `api` (root `api/`, FastAPI, entrypoint `app.main:app`). Top-level rewrites, in order:
  `/api` and `/api/(.*)` to `api`, then `/(.*)` to `web`. Vercel uses the first match, so the
  API rules must come first. The service receives the original path, so FastAPI keeps its
  `/api/v1` prefix. A request routed into a service never falls back to another rule: an
  unknown `/api/...` path is FastAPI's 404, not a Next.js page.
- **The API is public, not private.** Vercel's own starter keeps Python private behind a
  Next.js bridge. D26 exposes it directly so the browser can stream answers from it in Phase 1
  without a second hop. The API's own checks (the user's JWT, then RLS) are the boundary.
- **Keep-alive: `GET /api/v1/cron/keep-alive`, daily at 06:00 UTC** (Hobby: once a day, ±59
  minutes). It needs `Authorization: Bearer <CRON_SECRET>`, which Vercel's cron sends, and
  refuses everything if the secret is unset. It runs one query, a single id from `eval_runs`,
  through Supabase's REST API with the public anon key; `eval_runs` is the only table `anon`
  may read. No new privilege, no new `security definer` function, no new dependency.
- **The API reads the web app's `NEXT_PUBLIC_SUPABASE_URL` and anon key**, so Vercel holds
  one copy of each.
- **Python is pinned to 3.12** in `api/pyproject.toml` (`>=3.12,<3.13`), the same as the
  workspace root. Vercel supports 3.12 (its default), 3.13 and 3.14.
- **A bundle guard** (`scripts/bundle-guard.sh`, in CI) fails if Docling, PyTorch,
  Transformers or ONNX Runtime can be reached from `litlens-core` or `litlens-api`. Vercel's
  Python bundle limit is 500 MB.

## Outcome of the first deploy (slice 0.5b, 2026-12-02)
- **`packages/core` is found.** The Services build uses Python 3.12 (from `.python-version`) and
  uv 0.13.5, "installing the dependencies of uv workspace member litlens-api only" from
  `uv.lock`. A throwaway preview whose route imported `litlens_core` answered correctly from the
  deployed function, so core is importable at runtime. Fallback (a) was not needed. The API
  function is 6.68 MB. The project's Node setting is 26.x.
- **The cron is registered** (`/api/v1/cron/keep-alive`, `0 6 * * *`). A manual `vercel crons
  run` was triggered but its outcome could not be read (the CLI's log commands return nothing),
  so the success path is **unverified**; it also cannot succeed until the project has its
  Supabase variables.
- **The web side returned 500 on every page** because the project had no environment variables:
  the request proxy throws `NEXT_PUBLIC_SUPABASE_URL is not set` before any page renders. The
  API (separate service, no such dependency) was healthy. Nothing in the web app degrades
  gracefully when a variable is missing.
- The Vercel project deploys `main` to production on every push (GitHub integration).
- The build runtime is **Node 26.x** (the project setting), not the 22 that CI uses.

## Finished in slice 0.5d (2026-12-02)
- **Owner.** Likith Jayaram Gowda (D16) owns the Vercel, Supabase, Google Cloud and Cloudflare
  accounts and does every manual step. Done: the Turnstile secret and CAPTCHA, and the Vercel
  variables. Anonymous sign-ins (read back as off first, then switched on and confirmed). Earlier prompts named someone else; that was wrong.
- **Variables, Production only.** Config type: `NEXT_PUBLIC_SUPABASE_URL`,
  `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_SITE_URL`, `NEXT_PUBLIC_SUPPORT_EMAIL`. Secret type:
  `TURNSTILE_SITE_KEY` (Vercel refused Config for it) and `CRON_SECRET`. A Secret is still readable
  by the build and at runtime. No service-role key, no JWT secret, `LITLENS_API_DOCS` unset.
- **Fail the build, not the request.** Rejected: letting each page degrade when a variable is
  missing. Chosen: on `VERCEL_ENV=production`, `next.config.ts` throws, naming each missing or empty
  variable, so a broken deploy never replaces a working one. Preview, local and CI skip it.
- **Region `dub1`** in `vercel.json`, beside Supabase (West EU, Ireland); the function had been in
  `iad1`, which put an Atlantic round trip into every database call.
- **Hosted checks.** pgTAP is absent on the hosted project and we do not install it, so
  `supabase/checks/hosted_structure.sql` (14 read-only assertions) is the hosted check. Every
  hosted Supabase command uses `--remote` (and `--yes` where it changes something). Auth settings
  are changed with a scratch config (`--workdir`), never by pushing the repo's `config.toml`.

## Cron confirmed, and Google published (2026-12-04)
- **The keep-alive cron works.** The scheduled run on 2026-12-04 at 06:55:56 UTC reached Supabase
  with status 200 (from AWS Dublin, publishable key), so it goes through the rewrite to the `api`
  service. Registration was confirmed by `vercel crons ls` and the Vercel API.
- **Where to check.** `vercel crons ls` for registration (the owner's dashboard has no Cron Jobs
  page for this project). For a run: Supabase → Logs → API Gateway, filtered to pathname
  `eval_runs` (a GET with status 200), or Vercel Logs once the keep-alive's logging is live.
- **The endpoint now logs** one INFO line on success, with the `eval_runs` read time in ms, and one
  WARNING when the secret check fails. Neither contains the Authorization header or the secret.
- **Log retention is short:** about 1 hour on Vercel Hobby and about 1 day on Supabase Free.
- **The Google OAuth app was published** on 2026-12-04 ("In production"). Brand verification is not
  done: Google says the home page domain isn't verified to the owner.
- Still unproven: that one anon-key read a day is enough activity to stop Supabase pausing.

## Not yet confirmed (as written before the first deploy; both since confirmed)
1. **`packages/core` sits outside the `api/` service root.** Vercel documents neither uv
   workspaces nor dependencies outside a service's root. If the build cannot find
   `litlens-core`, stop: the options (vendoring core into the API build, or one Python service
   rooted higher up) are a decision, not a workaround. `litlens-core` is not a name on PyPI
   (checked 2026-12-01), so a resolver that wrongly looks there fails rather than installing
   a stranger's package. We do not register the name; the lock check below closes the real risk.
2. **Whether the cron request goes through the rewrites to the `api` service.** Vercel's cron
   docs describe a GET to the deployment URL and say nothing about Services. Confirmed on
   2026-12-04: it does (see above).

## Hardening added in slice 0.5b
- **The API's docs are off by default.** FastAPI's interactive docs and OpenAPI schema list every
  route on a public API, so they are served (under `/api/docs`, `/api/redoc`,
  `/api/openapi.json`) only when `LITLENS_API_DOCS` is exactly `1`; unset, empty, `0`, `false`
  or a typo leave no docs routes at all.
- **Workspace packages can never come from a package index.** Rather than register our names on
  PyPI, `scripts/check_lock_sources.py` fails CI unless `uv.lock` locks `litlens-core`, `-api`
  and `-worker` from local paths and nothing depends on them by version, and CI installs with
  `uv sync --locked` so a lock that disagrees with the workspace fails instead of re-resolving.
  Whether Vercel's own build installs with `--locked` is not documented; the first build log
  must say which installer and command it used.
- **The upload limits live in `litlens_core.limits`** (20 MiB a file, 50 MiB a student, 30 papers,
  60 pages), and a test requires the `papers` bucket's limit in the migrations to equal it.

## Consequences
- The privileged surface is unchanged. The only new secret is `CRON_SECRET`, and it unlocks
  one read-only query that anyone could run with the public anon key anyway.
- `supabase test db --remote` is now dangerous in principle, because it runs against the hosted
  project. A test in `supabase/tests/isolation/test_guard.py` fails CI unless every `.sql` file
  under `supabase/tests` opens with `begin;`, closes with `rollback;`, and contains no commit,
  `end;`, dblink, pg_background or psql meta-command. The race test, which commits on purpose,
  stays a `.psql` file behind the local-only guards from slice 0.3d.
- If Services gives trouble, the fallback (two Vercel projects with a rewrite) is a deliberate
  decision for the owner, because it brings back cross-origin cookies.
