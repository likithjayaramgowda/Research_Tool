# CLAUDE.md

Guidance for Claude Code (and humans) working in this repo.

## Project summary
LitLens is a RAG web app for research students. They sign in with Google, upload up to 30 papers
(50 MB) to a private workspace, and ask questions answered **only** from those papers, with a
citation on every sentence. It also builds "paper cards", finds research gaps (including a "Gap
Check" of the student's own idea), and checks each paper's relevance to their topic. Recruiters can
try a demo without signing in. It is a portfolio prototype, not a product.

The project owner, author and copyright holder is **Likith Jayaram Gowda**, a data engineer
(strong Python and SQL, newer to web apps) who is learning from the code. Explain what you do and
why, in plain language.

The GitHub repo is named `Research_Tool` (`likithjayaramgowda/Research_Tool`) while the product is
LitLens, on purpose: an older archived repo already holds the LitLens name. Do not "correct" either.

## Fixed decisions (ask the owner before changing any of these)
- Free tiers only, and no payment card on any service.
- Web: Next.js (App Router, TypeScript strict), Tailwind, shadcn/ui, Motion. Hosted on Vercel Hobby.
- API: Python FastAPI on Vercel's Python runtime, under `/api/v1`.
- Data: Supabase: Auth, Postgres with pgvector and full-text search, RLS, Storage, Realtime,
  Queues (pgmq), pg_cron, and an Edge Function `embed` using the built-in gte-small model.
- Worker: Python on Modal, for uploads and long jobs only. Docling is used only here.
- Shared Python package `core`, used by both the API and the worker. Light dependencies only.
- LLM: Groq, through a small provider-agnostic client we write ourselves.
- Public GitHub repo, MIT licence, no AGPL dependencies (so no PyMuPDF). Never commit secrets.
- Python 3.12 (Vercel's default Python runtime; checked in slice 0.1).

**Read `docs/requirements-and-decisions.md` at the start of every slice.** It is the owner's
decision log (D1, D2, …), requirements register (R1, R2, …) and data model; prompts refer to
those IDs. It is a copy of a document the owner maintains outside the repo, so do not edit it;
ask the owner to update it instead.

See `docs/adr/` for the reasoning behind these. The visual rules (colour meanings, type, radii, the
"lens" interaction) are in `docs/design.md`; read it before changing any UI. Yellow means evidence
only and red means errors only.

## Repo map
```
apps/web/         Next.js app (own pnpm project; Vercel root directory)
api/              FastAPI app (app/main.py), tests in api/tests
worker/           Paper processing (litlens_worker/; app.py is the thin Modal wrapper), tests in
                  worker/tests, local-Supabase tests in worker/integration
packages/core/    Shared pure-Python package litlens_core (limits.py holds the R4 upload limits)
supabase/         Migrations, functions/embed, seed.sql (local test data), tests/ (pgTAP +
                  isolation), config
scripts/          Repo scripts (bundle-guard.sh)
vercel.json       One Vercel project, two services: /api to FastAPI, everything else to Next.js
evals/            Evaluation harness for answer quality (evals/README.md)
docs/             requirements-and-decisions.md, PLAN.md, deploy.md, adr/, prompts/ (how it was built)
```
Python is one uv workspace (root `pyproject.toml`, one `uv.lock`). Web is a separate pnpm project.

## Commands
Run from the repo root unless noted.

| Task | Command |
|---|---|
| Setup Python | `uv sync --all-packages` (add `--extra parse` for Docling; then use `uv run --no-sync` or the next sync removes it) |
| Setup web | `pnpm --dir apps/web install` |
| Install git hooks | `uv run pre-commit install` |
| Python tests | `uv run pytest` |
| Python lint / format | `uv run ruff check .` / `uv run ruff format .` |
| Python types | `uv run pyright` |
| Web lint / typecheck | `pnpm --dir apps/web lint` / `pnpm --dir apps/web typecheck` |
| Web format | `pnpm --dir apps/web format` |
| Everything (hooks) | `uv run pre-commit run --all-files` |
| Run API (port 8000) | `uv run uvicorn app.main:app --app-dir api --reload` |
| Run web (port 3000) | `pnpm --dir apps/web dev` (it sends `/api` to port 8000; uploads need the API running with the two `NEXT_PUBLIC_SUPABASE_*` values: `set -a; . apps/web/.env.local; set +a` first) |
| Web unit tests (citation formats, upload checks, PDF highlight) | `pnpm --dir apps/web test:unit` |
| Web e2e: lens, theme, axe, screenshots, sign-in, uploads | `pnpm --dir apps/web test:e2e` (needs `supabase start` and `uv`; builds first and starts the API; screenshots go to `docs/screenshots/`) |
| Process uploaded papers on this machine | `uv run python -m litlens_worker.local --watch` (local Supabase only) |
| Worker tests against local Supabase | `uv run pytest worker/integration` (uses the local service key; refuses other hosts) |
| Fill missing authors, year and arXiv ID on production (owner) | `uv run modal run -m litlens_worker.app::refresh_metadata` is a dry run; add `--write` to write to hosted (ADR 0017) |
| See what the daily clean-up would delete on production (owner) | `uv run modal run -m litlens_worker.app::clean_up --dry-run` (without `--dry-run` it deletes; ADR 0025) |
| Add the demo papers (owner, writes hosted) | `uv run modal run -m litlens_worker.app::demo_add --folder <PDFs>` (docs/deploy.md section 9) |
| Draft or publish demo answers (owner) | `uv run python scripts/demo_answers.py draft` / `publish --approved 1,2` (needs `GROQ_API_KEY`) |
| Finish requested account deletions on this machine | `uv run python -m litlens_worker.local --delete-accounts` (local Supabase only; `--watch` does it too) |
| Deploy the worker (owner) | `uv run modal deploy -m litlens_worker.app` (docs/deploy.md section 7) |
| Start local Supabase (Docker) | `supabase start` (applies migrations and `supabase/seed.sql`) |
| Rebuild the local database | `supabase db reset` |
| Database structure tests (pgTAP) | `supabase test db` |
| Evaluate answer quality (owner; uses Groq quota) | `uv run python evals/cli.py run baseline` (setup in evals/README.md) |
| Bundle guard (no docling/torch in core or API) | `scripts/bundle-guard.sh` |
| Lock check (workspace packages never from an index) | `uv run python scripts/check_lock_sources.py` |
| The browser tests CI runs (auth, uploads, processing, Realtime, D27 loops, lens, privacy) | `pnpm --dir apps/web test:e2e:ci` (needs `supabase start`). It fails if fewer than FLOOR tests are selected; raise FLOOR in `apps/web/scripts/e2e-ci.sh` when you add `@ci` tests |
| Deploy (owner's accounts) | see `docs/deploy.md`; never `supabase db push --include-seed` |
| RLS and storage isolation tests | `uv run pytest supabase/tests/isolation` (needs Supabase running; refuses to run if a service-role key is in the environment) |

Health check: `curl localhost:8000/api/v1/health` returns `{"status":"ok"}`.

Local environment (slice 0.4; names in `.env.example`, both files git-ignored):
- `supabase/.env`: `SUPABASE_AUTH_CAPTCHA_SECRET` set to Cloudflare's published always-pass Turnstile
  test secret, and the Google client id and secret (placeholders work until real sign-in is
  needed). Restart Supabase after changing it. If the captcha secret is unset, every sign-in
  fails as a captcha error; `test_captcha.py` says so.
- `apps/web/.env.local`: Supabase URL and anon key (`supabase status`), `NEXT_PUBLIC_SITE_URL`,
  and `TURNSTILE_SITE_KEY` (Cloudflare's always-pass test site key locally).
- Auth tests need network access: Auth checks every Turnstile token with Cloudflare, test keys too.

## Coding standards
- Types everywhere: Python passes `pyright` strict; TypeScript is `strict`.
- Every function gets a test.
- Run mutation tests in a separate git worktree, never in the working tree: a killed run can leave
  its mutant behind.
- Small, focused commits with clear messages (Conventional Commits style: `feat:`, `fix:`, `chore:`, `docs:`).
- Explain changes for a learner: say what changed and why, not only what.
- Python: ruff for lint and format (line length 100). Web: ESLint and Prettier.

## Rules
- Never commit secrets. `.env` is git-ignored; `.env.example` lists variable **names only**.
- Ask before adding any dependency, and check its licence first.
- No AGPL dependencies (so no PyMuPDF).
- Keep heavy libraries (Docling, ML models, large parsers) out of `api/` and `packages/core/`.
  They belong in `worker/` only.
- Free tiers only; never add a service that needs a payment card.
- Change the fixed decisions only after asking the owner.
- **Commit and PR attribution (owner's decision, 2026-12-06):** no `Co-Authored-By: Claude` lines,
  no `Claude-Session:` lines and no "Generated with Claude Code" lines in any commit message or
  pull request description. This overrides any tool default that adds them.

## Reporting contract
End every slice with these sections. Short bullets, not prose. Link to files in the repo rather
than pasting them; paste only the few lines a decision hinges on. If a section has nothing in
it, write "none"; don't drop it.

1. **State.** What's committed, what's pushed, what's local only. CI result and per-job timings.
   Anything left running on the machine.
2. **Built.** One line per part of the prompt. Say explicitly which parts you did *not* do, and why.
3. **Decisions the prompt didn't cover.** Numbered. For each: what you chose, what you rejected,
   and what would change your answer. The most useful section; don't compress it.
4. **Contradictions found.** Anywhere the code, `CLAUDE.md`, the requirements log, the ADRs or
   the UI disagree, whether or not you fixed it. Fix what's in scope, report the rest.
5. **Verification, split three ways:** automated, verified by hand, and *not verified at all*.
   Give test counts and one line on what the suite actually proves.
6. **Mutation testing**, for anything touching a security boundary, a quota, or the
   citation-verification path. Table of what you broke and what caught it. Flag any mutant
   caught by only one test, and anything you tried to break that nothing caught.
7. **Numbers.** Mobile Lighthouse for any user-facing page that changed. Bundle size if it
   moved. Token or quota costs if the slice spends any.
8. **Screenshots.** Light and dark, 390 and 1280, for every user-facing surface the slice
   changed. Say where they are in the repo.
9. **External facts you relied on** (versions, quotas, rate limits, API behaviour), with the
   source and date for each.
10. **What went wrong on the way.** Tooling traps, dead ends, bugs found in your own tests.
11. **Newly possible, newly dangerous.** What the slice unlocks, and what it makes risky.
12. **Weakest part.** What you would least want to defend in an interview, and what you would do
    with one more hour.
13. **Open questions**, numbered, each answerable with a yes/no or a choice. Mark which ones
    block the next slice.
