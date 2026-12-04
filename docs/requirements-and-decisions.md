# LitLens: Requirements & Decisions Log
_Living document. Read this first in any new LitLens chat. Last updated: 2026-12-04, evening (slice 1.1 amendments: R4, D31, upload flow, D32 deploy order; open items 13–16). Earlier the same day: (D31 papers RLS; open item 12 resolved; D6 amended: app published, brand verification not done; cron confirmed; new gotchas). Earlier: 2026-12-02 D23 corrected, deploy gotchas; 2026-12-01 D27 amended, D28 JWT secret, D29 draft copy, D30 20 MiB bucket._

- **Author and copyright holder:** Likith Jayaram Gowda (D16).
- **Repo:** github.com/likithjayaramgowda/Research_Tool (D18). The product is still called LitLens everywhere else.
- **Master plan:** [LitLens — Final Project Plan](https://claude.ai/artifact/HVLRF17DMCtBgGovvfc831). It covers phases, to-dos, done-when checks, evaluation targets, risks and the timeline.
- **Progress and current status:** `claude/litlens-progress.md`, updated after every slice.
- This log holds decisions and verified facts. **A copy lives in the repo** at `docs/requirements-and-decisions.md`, and `CLAUDE.md` tells Claude Code to read it at the start of each slice. **Re-copy it whenever this file changes**, or the two drift apart.

## Vision
LitLens is a RAG web app for research students. Each student signs in with Google, uploads papers to a private workspace, and asks questions that are answered only from those papers, with citations. LitLens also extracts structured information and finds research gaps, including checking a student's own gap idea against their papers. It also checks each paper's relevance to the student's topic.

**Goal (D1):** a portfolio-grade prototype with a public link on Likith's resume and portfolio, so recruiters can try it. Not a product launch.

## Working agreement
- **Process:** discuss, decide, log the decision here, write the final plan, then build in thin slices.
- **Code:** Claude Code writes all of it from prompts prepared in this project. It runs as the VS Code extension on the dev laptop, and its end-of-task reports are pasted back here.
- **Prompt log:** every prompt is saved in the repo under `docs/prompts/` (D15).
- **Repo docs:** `CLAUDE.md`, a `docs/` copy of the plan and of this log, and an ADR for each decision.
- **Learning track:** done by Likith, as the author who presents the project in interviews (D16). Each phase has a concept explainer, an explain-it-back quiz, and one piece he writes or rewrites himself: UI microcopy, the RLS policy, chunking, the hybrid-search SQL, the golden questions, Gap Check screening, the threat model.
- **Hard constraints:** free-tier tools only, and no payment card on any service (D2).
- **Dev machine:** HP EliteBook x360 1040 G8, Intel Core i7-1165G7 (4 cores / 8 threads), 32 GB RAM, 1 TB, integrated graphics only, Ubuntu 26.04.1 LTS.
  - The whole stack runs locally: Supabase CLI in Docker, the worker, the parser and the embeddings.
  - Ollama is only for small offline prompt tests.
  - Pin the Python version per project with uv.

## Decision log
| ID | Decision | Reason |
|---|---|---|
| D1 | v1 is a portfolio prototype with a public link for recruiters. Any Google account can sign in. No public launch. | Portfolio goal |
| D2 | No payment card on any service, so the worst case is a service pausing until its quota resets. Cloudflare R2 is dropped; PDFs stay in Supabase Storage (1 GB) behind guardrails. | A card on file makes overage billing possible |
| D3 | LLM quota: shared keys with per-student daily caps in v1. Optional bring-your-own key in v1.1, kept in the browser and sent per request, never stored or logged. | Confirmed in chat |
| D4 | Public GitHub repo. Secrets are never committed (.env plus GitHub secret scanning). No AGPL dependencies, so PyMuPDF is out. MIT licence. | Portfolio visibility; clean licensing |
| D5 | Every user-facing LLM call goes through Groq. Gemini's free tier is used only for the author's own dev work on public papers. **See D24(d): published evaluation numbers also run on Groq.** | EU/UK recruiters (Gemini's free tier isn't allowed for apps there); privacy |
| D6 | Google sign-in uses only basic scopes (openid, email, profile). The OAuth app is published so any Google account works, with free brand verification so the sign-in screen shows "LitLens". **Amended 2026-12-04:** the app is published ("In production"), so any Google account can sign in. Brand verification is **not done**: Google rejected it because the home page domain isn't verified to the owner (fix: Search Console URL-prefix property with an HTML meta tag, then wait 24 h), and the Supabase callback domain can't be verified on the free plan anyway. Milestone A ships with the Supabase domain on the consent screen. | Clarifies R2 |
| D7 | Verdicts for R1, R3, R4, R5, R7 and R8 accepted; no objections were raised. | n/a |
| D8 | Recruiters can try the demo without signing in: an anonymous Supabase session behind a Turnstile bot check, read access to the demo workspace, and a small live-question allowance. Uploading needs Google sign-in. | Confirmed in chat |
| D9 | Uploads from accounts inactive for 30 days are deleted. The upload screen says so clearly. | Confirmed in chat |
| D10 | Gap Check design confirmed. The wider-literature search ships right after the core works. | Confirmed in chat |
| D11 | Extensibility is a requirement: features can be added after the core without rewrites (R15). | Confirmed in chat |
| D12 | Architecture v1 approved, including Python FastAPI on Vercel for the API. | Confirmed in chat |
| D13 | Pace is as fast as possible. Targets at ~15–20 h/week: Milestone A (resume-ready link) on 13 Dec 2026, Milestone B (full v1) on 10 Jan 2027, Milestone C (extras) on 24 Jan 2027. | Confirmed in chat: ASAP |
| D14 | Demo papers cover RAG and LLM evaluation and must be CC BY licensed. Likith writes the 60-question golden set: 40 answerable, 20 unanswerable. | Best for hiring |
| D15 | Prompt log in `docs/prompts/`, plus a README section "How I built it with AI". | Honest AI use; interview value |
| D16 | The project author and copyright holder is Likith Jayaram Gowda. His name goes in the LICENSE, README, package metadata, CLAUDE.md and the plan doc byline, and the GitHub repo lives under his account. The learning checks and hand-written pieces are his. | Stated in chat on 2026-11-19 |
| D17 | Design direction: a light table for reading papers. White sheets on a cool desk, ink text, and one highlighter yellow that only ever means evidence. Palette: Desk #E9EDF0, Sheet #FFFFFF, Ink #18233A, Graphite #5B6675, Highlighter #FFE14D (citations and highlighted passages only), Alert #B42318 (errors only); the dark mode keeps the same meanings on a deep ink-navy desk. Type: Literata for reading, headings, answers and passages; Atkinson Hyperlegible Next for UI. Signature interaction: the lens, where choosing a citation focuses its source passage. Avoided: gradients, shadow-card grids, all-caps labels, eyebrows, arrows on buttons, monospace labels. | Grounded in reading and checking papers; avoids generic templates |
| D18 | The GitHub repo is named `Research_Tool`, under likithjayaramgowda. An earlier broken LitLens repo keeps the `LitLens` name and stays archived. The app, the docs and the UI still say LitLens; only the repo name differs. The local Supabase `project_id` is `litlens`, which the race test depends on. | Stated in chat on 2026-11-23 |
| D19 | Motion: a live animated background, but only on screens with nothing to read — home, sign-in and empty states. The reading surfaces stay still. The animation is a **live demo loop** of the real interaction, built from the real design-system components on sample data, not a video, GIF or canvas particle library. It must honour `prefers-reduced-motion`, pause when off-screen or hidden, cause no layout shift, and keep home's mobile Lighthouse performance at 90 or above (measured 98 on production, 2026-12-02). D17's avoid list still applies. Sign-in plays once rather than looping. | Motion behind long-form reading text would fight the core task, and a demo loop sells the product in the first seconds |
| D20 | The citation style switcher (APA 7, MLA 9, Chicago author-date, Harvard, IEEE, Vancouver) and the References block stay in the app shell, expanding R5. Condition: references degrade gracefully — render what is known, mark the gaps, never invent a volume, issue, page range or journal. Revisit once slice 1.2 shows what Docling extracts. The same principle applies to paper cards. | A fabricated reference would undercut "every claim is checkable" |
| D21 | Usage is recorded against `auth.users(id)`, not `profiles(id)`, so anonymous demo sessions are metered. Anonymous sessions get no profile row. The demo collection has no owner, is seeded by a migration with a fixed id, and is readable by every authenticated session; only the service role writes to it. | The anonymous allowance (D8) has to be enforced somewhere, and the API on Vercel is stateless |
| D22 | Metering and activity go through **one `security definer` function**, `public.record_usage(kind)`, called with the user's own JWT. Its only argument says what to count, never whose. Check and count happen in a single statement. Users have no direct write on `usage_daily`, and `last_active_at` is not user-writable. **The API never holds the service-role key**; the Modal worker stays the only service-role component. A pgTAP check lists every `security definer` function in `public` and fails CI when a new one appears. | The API is internet-facing and the worker is not. One narrow, enforced surface beats an asserted one |
| D23 | Live answers given to anonymous demo sessions are **not persisted**; they are held in the client for the session. Traces still go to Langfuse. **Corrected 2026-12-02:** anonymous sessions store no answers or messages, but their question count is still written to `usage_daily` through `record_usage` (D21, D22, D25); that count is their only database write. | Keeps the 500 MB database for real users and the RLS story clean |
| D24 | **Quota governance.** (a) Allowances: signed-in 10 questions and 1 Gap Check a day; anonymous 3 questions, no Gap Checks. (b) A **global daily ceiling**, 100 weighted questions, Gap Check weight 6, tunable by `UPDATE` on `private.quota_settings` with a `CHECK` constraint as a backstop. Both counters are charged in one statement; a refused call charges nothing. (c) At the ceiling, precomputed demo answers keep working — they bypass metering entirely — and live questions are refused with a distinguishable code (`ceiling_reached` versus `allowance_spent`). (d) **Amended 2026-11-25: published evaluation numbers run on Groq, the production path.** The full 60-question run moves from nightly to **weekly** (~300K tokens once a week rather than every day); the per-PR subset shrinks and is path-filtered to changes touching prompts, retrieval or core. Gemini is for local iteration only, where relative movement is what matters. Every published run names its provider, model and prompt version. | Per-user caps cannot protect an org-wide quota: three Groq models give ~600K tokens a day across everyone. The original (d) sent evals to Gemini to avoid contention, but that would have published faithfulness and citation-accuracy numbers for a model no user ever touches, which is worse than the contention it solved |
| D25 | **Activity is any session, not just a metered event.** An `activity` kind on `record_usage` counts nothing, is not blocked by the ceiling, and only stamps `last_active_at`, called once per session on load, so reading your library keeps your data alive under D9. The remaining allowance is read by widening the `usage_daily` select policy to `auth.uid()`, so anonymous sessions see their own row; writes stay function-only. **The `activity` kind also returns the caller's allowance and remaining counts** as jsonb, so the web app doesn't keep its own copy of the numbers to drift out of date. Metered kinds still return a bare number. | Deleting a user's papers because they read without asking would be a bug, not a policy. Returning the allowance from a call the app already makes avoids both a duplicated constant and a second privileged function |
| D26 | **Deployment shape: one Vercel project using Vercel Services.** `/api` and `/api/*` rewrite to the FastAPI service; a catch-all sends everything else to Next.js, and the API rules must come first. Same origin, one set of environment variables, one domain. Services is in beta on all plans, so if it causes trouble the fallback is two Vercel projects with a rewrite between them. Reference: `vercel-labs/python-nextjs-starter`, which needs Node 22, Python 3.12–3.14, uv and Vercel CLI 62.1 or newer (the CLI minimum isn't stated in Vercel's docs; unverified). The deployed project actually builds on Node 26.x with Vercel CLI 68.2.0 (2026-12-02), functions in dub1. Note: the starter keeps Python private behind Next.js; D26 makes `/api/*` public, which Vercel's routing docs support. **Verified 2026-12-04:** the daily cron works with Services and passes through the rewrite to the API. | Same-origin removes CORS entirely and avoids cross-site cookie problems for Supabase auth, which is the part most likely to break subtly. Checked 2026-11-26 |
| D27 | **The highlighter is never shown faded.** In the quieter sign-in variant of the demo loop (D19), reducing opacity turned #FFE14D into an olive #49472E on the dark ink-navy desk, which no longer reads as evidence. Either omit the highlight beat from the faded variant, or keep the highlighter at its true value and fade everything around it. **Amended 2026-12-01:** the sign-in loop omits the highlight *and* the citation chips (the chips are highlighter yellow too). The home and empty-library loops keep the highlighter at true #FFE14D with ink text on it, and a `.demo-tone` style fades every other colour toward whatever is behind the loop, with no opacity on the yellow. The yellow may pass through partial opacity only in sub-second transitions (fade-in, loop restart), never at rest. | D17's rule is that one yellow means exactly one thing. A muddied highlighter is worse than no highlighter, because it teaches the eye that the colour is decorative. The home loop is the first screen a recruiter sees, so it keeps its evidence beat |
| D28 | **The API never holds `SUPABASE_JWT_SECRET` either.** Whoever holds it can sign a service-role token, so it is as powerful as the service-role key (D22). Removed from `.env.example`. If token verification is ever needed in the API, it uses Supabase's public signing keys. | Extends D22; nothing used the secret |
| D29 | **No visible placeholder copy on public pages.** Placeholder strings are wrapped in `draft()` from `apps/web/src/lib/copy.ts`, which returns the text unchanged; `grep -rn 'draft(' apps/web/src` lists everything still to rewrite. The unlinked, noindexed `/design` specimen page is exempt. | Recruiters see these pages before Likith's microcopy is written |
| D30 | **Storage bucket enforces 20 MiB per file**, matching R4. The storage migration was edited in place on 2026-12-01 because it had never been pushed to a hosted project. Tests: exactly 20 MiB accepted, one byte more refused and not stored. | The bucket allowed 50 MB per file, contradicting R4; the bucket is the backstop behind the upload-intent check |
| D31 | **RLS policy for `papers`** (worked out 2026-12-04, Likith's hand-written piece). **See:** a paper whose collection is yours, or the demo collection; this includes signed-in users, so a recruiter upgrading from the demo to Google keeps seeing the demo. **Add and delete:** only in your own collection. **Change:** only your own papers, and only the `title` column (column `GRANT`); status, progress, file path and collection stay system-written, because a user-set status could mark a half-processed paper ready and a user-set path could point at another student's PDF. **Demo:** read-only for every session; only the worker (service role) writes to it. Anonymous sessions are blocked from every write because `private.signed_in_uid()` is NULL for them. The upload screen never offers the demo as a destination; deleting a paper asks for confirmation. **Rejected for v1:** session-only uploads for demo visitors (backlog). **Amended in slice 1.1 (2026-12-04), policy itself unchanged:** (a) an extra restrictive insert rule makes every new paper start empty, in "uploading" status, at its own storage path, because the insert policy alone would accept a forged "ready" status or someone else's path; (b) `status` is also granted, but a trigger allows only `uploading → uploaded`, and only when the file exists; every other status is the worker's; (c) storage accepts a file only for the caller's own paper that is still waiting, and never overwrites (replaces the 0.3 "any file in your folder" rule). | The demo is shared by everyone, so any write to it is public to everyone and would also mix unrelated papers into a curated set. RLS decides rows; only a column grant can restrict which columns change |
| D32 | **Deploy order: hosted migrations before the push to `main`.** Every push to `main` deploys to production, and in 1.1 Vercel went live about three minutes before the migrations, so uploads would have failed in that gap. Additive (backward-compatible) migrations go to hosted first, then the code is pushed. A migration the old code can't run against needs a plan agreed here first. | Found in slice 1.1 |

## Requirements register
Status key: PROPOSED · AGREED · LATER · DROPPED

| ID | Requirement | Verdict / notes | Status |
|---|---|---|---|
| R1 | Beautiful, interactive UI | Next.js, Tailwind, shadcn/ui and Motion, with D17. Motion scoped by D19. | AGREED |
| R2 | Login | Google sign-in for any Google account (D6), plus anonymous demo sessions (D8). | AGREED (email/password: LATER) |
| R3 | Private workspace per student | Postgres RLS; the API queries with the user's JWT. Anonymous sessions arrive as `authenticated`, so policies use the `is_anonymous` claim, not the role. `papers` policy: D31. | AGREED |
| R4 | 50 MB / 30 papers per student, 20 MB per file | Enforced server-side at upload intent (slice 1.1) with readable codes. **Amended 2026-12-04:** also enforced by a database insert trigger that takes a per-student lock, so simultaneous uploads can't slip past a limit (race-tested: from 28 papers, 10 parallel inserts → exactly 2 succeed); the trigger returns the same readable codes. The 50 MiB total counts the declared size (open item 13). The bucket enforces 20 MiB per file as a backstop (D30); the upload check must use the same binary units. Scanned PDFs rejected in v1. Page limit 60. | AGREED |
| R5 | Answers only from papers | "Every claim is checkable": sentence-level citations, the passage highlighted in the PDF, abstain when evidence is weak, verification checks, faithfulness evals. Six citation styles with a References block (D20). | AGREED |
| R6 | Research gaps | (a) Author-stated. (b) AI-suggested across papers. (c) Gap Check. Wider-literature check right after the core (D10). | AGREED (wider check: LATER) |
| R7 | Information extraction | Paper cards plus a comparison table. Text and tables in v1. One current card per paper, replaced on re-run. | AGREED |
| R8 | Relevance to topic | A research profile and a relevance label with quoted reasons; each verdict stores the topic it was checked against. | AGREED |
| R9 | Free tier only | Portfolio scale, no card anywhere | AGREED |
| R10 | More features later | Backlog, made possible by R15 | AGREED |
| R11 | Recruiter demo | ~10 CC BY papers on RAG and LLM evaluation (D14). Suggested questions are precomputed, which also keeps the demo alive at the ceiling (D24c). Metered per D21/D22, answers not stored per D23. | AGREED |
| R12 | Always awake | A daily Vercel cron as keep-alive (`GET /api/v1/cron/keep-alive`, 06:00 UTC, Bearer secret, fails closed, one anon-key read of `eval_runs`); pg_cron stops when the project pauses. Recruiter-facing paths only use services that never sleep. Confirmed firing on production 2026-12-04; logs one INFO line with the read time on success and one WARNING on a refused secret. | AGREED |
| R13 | Open sign-up guardrails | Per-student caps and a global ceiling (D24), a global cap on active workspaces, 30-day clean-up (D9/D25), rate limits, Turnstile. | AGREED |
| R14 | Portfolio polish | Landing page, "How it works" with the diagram, a public eval page naming provider and model per run (D24d), a README with a GIF, ADRs. | AGREED |
| R15 | Extensibility | See the extensibility design below. | AGREED |

## Gap Check design (R6c), AGREED
- **Input:** the student's own gap idea or research question.
- **Split** it into parts: method, task, data, region/setting, metric.
- **Check every paper, not just the top-k results:** screen cheaply first with exact keyword plus vector search per part; then the LLM rates each paper on each part (covers / partly / doesn't), working from paper cards and reading passages only for borderline papers. Every rating quotes its supporting sentence.
- **Output:** an object holding a coverage grid (papers × parts), a verdict, the closest papers and what each lacks, and keyword hit counts as deterministic evidence.
- **Runs as a background job** with status and live progress, so the row exists from the moment it is queued. The user may queue and delete their own, never update one.
- **Boundary:** "not covered" means not in the uploaded papers. The wider check uses Semantic Scholar / OpenAlex, never the model's memory.
- **Cost:** ~30K tokens, so it weighs 6 against the global ceiling (D24) and has its own daily cap.
- **Interview angle:** top-k retrieval proves presence, never absence. Proving absence needs an exhaustive pass, kept affordable by screening cheaply first.

## Architecture v1 (APPROVED, D12)

### Components
- **Web app:** Next.js (App Router, TypeScript) on Vercel Hobby, with Tailwind, shadcn/ui and Motion. PDF.js (react-pdf) with highlight overlays from the parser's bounding boxes. Supabase JS for sessions and Realtime.
- **API:** Python FastAPI on Vercel's Python runtime: chat (retrieve → generate → verify → stream), upload intents, job enqueueing, usage caps, demo answers, the DOI/arXiv check, and the daily maintenance endpoint. It queries with the user's JWT only and never holds the service-role key or the JWT secret (D22, D28). Deployment shape: D26 (Vercel Services, same origin), ADR 0013. It reads the web app's `NEXT_PUBLIC_SUPABASE_URL` and anon key so Vercel holds one copy of each.
- **Supabase:** Auth (Google plus anonymous behind Turnstile); Postgres with pgvector HNSW, tsvector, RLS, `private` helpers, `public.record_usage`, and `hybrid_search`; a private `papers` bucket with per-user folders and a `demo/` folder; Realtime; pgmq queues and pg_cron; Edge Function `embed` using the built-in gte-small (384-dim), the only embedder for both chunks and queries.
- **Worker:** Python on Modal. Docling parsing → section-aware chunks → embeddings via `embed` → paper card → relevance → author-stated gaps, plus Gap Check and AI-suggested gap jobs. It uses the service-role key and is the only privileged component. Fallback parser: pypdfium2 plus layout rules.
- **LLM layer:** a thin provider-agnostic client on the OpenAI-compatible API, with a fallback chain across Groq models that reads rate-limit headers, JSON-schema outputs validated with Pydantic, and per-user token accounting. The Gemini adapter serves local iteration only (D24d).
- **Shared Python core (`packages/core`):** models, chunking, versioned prompts, citation parsing and verification, the LLM client and quotas. Docling lives only in the worker. A bundle guard in CI keeps torch, Docling, Transformers and ONNX Runtime out of core and the API.
- **Ops:** GitHub Actions for lint, types, tests and a database job that starts Supabase and runs the RLS suite; a path-filtered eval subset per PR and the full 60-question eval weekly, both on Groq (D24d). Langfuse Cloud Hobby for traces, storing question and chunk IDs rather than paper text. A daily Vercel cron for keep-alive, the 30-day clean-up and usage resets.

### Request flows
- **Question:** browser → API with the user's JWT → `embed` → `hybrid_search` RPC → abstain without calling the LLM if evidence is weak → otherwise stream from Groq with numbered sources → map citations and run deterministic checks (every sentence cited, cited IDs exist, quoted spans match) → optional LLM-judge pass if evals justify it → save the message and trace, and record usage through `record_usage`. Anonymous sessions skip the message save (D23).
- **Upload (built in 1.1, ADR 0014):** browser asks for an upload intent → the API checks caps and inserts the paper with the user's JWT (the database trigger re-checks the caps under a lock) and returns a signed upload URL, signed with the user's JWT, no service role → the browser uploads straight to Storage (Vercel caps function bodies at ~4.5 MB), one file at a time → the browser calls complete → the API confirms the file exists and moves the paper to `uploaded` → **a database trigger enqueues the parse job in the same transaction** (`pgmq` queue `parse_jobs`) → the worker processes it → progress reaches the UI via Realtime from a 0–100 field on `papers`, since chunking and embedding aren't measured in pages and the page count is unknown until the parser opens the file.

### Data model (built in slice 0.3)
profiles · collections · papers · chunks · paper_cards · relevance · gap_checks · messages · usage_daily · demo_answers · eval_runs. Private: `daily_allowance` · `quota_settings` · `usage_global`.

- Ownership flows `auth.users` → `profiles` → `collections.owner_id` → everything else, cascading on delete, which also gives R14's delete-account for free.
- The demo collection has a null owner and a fixed id, with at most one enforced by a partial unique index (D21).
- Every table holding generated output stores what produced it: `model` and `prompt_version` for LLM tables, `embedding_model` and `chunker_version` for chunks. This is what makes R15's "re-run jobs, don't rebuild" work.
- `papers` carries nullable reference metadata from day one for D20. Paper-card fields are nullable for the same reason.
- `chunks.fts` is a stored generated tsvector; the vector column is nullable until `embed` has run, with a check tying it to `embedding_model`.
- `gap_checks.paper_ids` is a snapshot array, so a historical check still reads correctly after a paper is deleted. `result` is an object, null until the job finishes.
- Foreign keys are not indexed automatically, so `papers(collection_id)` and `collections(owner_id)` carry explicit indexes.
- Limits (30 papers, 50 MB, 60 pages) are enforced at upload, not as constraints (R4). The bucket's 20 MiB per-file limit is the one storage-level backstop (D30).
- `eval_runs` is the only table the `anon` key may read; the keep-alive depends on it.

### Key decisions (ADR candidates)
1. Split by latency: the interactive path is always awake; the background path can sleep.
2. Postgres is the backbone: relational data, vectors, keyword search, queue, schedules and RLS in one database.
3. One embedder (Supabase gte-small) for chunks and queries.
4. Python for all AI logic; TypeScript only for the UI.
5. The demo runs on anonymous sessions, Turnstile and a question allowance; suggested questions are precomputed and bypass metering.
6. A thin custom LLM client instead of a heavy framework.
7. The reranker waits until evals justify it.
8. RLS is the tenancy boundary; the worker's service-role key is the single privileged path, with one narrow `security definer` function as the only exception (D22), guarded by a pgTAP check that fails CI if a second appears.
9. Evaluation runs on the production provider, and eval frequency is traded against quota instead (D24d). Measuring a stack nobody uses is worse than running evals less often.

### Extensibility design (R15)
Feature modules behind flags, each owning its migration, routes, job type, prompts and UI page · the upload pipeline as a chain of jobs · swappable Parser, Embedder, LLMClient and Retriever interfaces with version-stamped results · a `collections` table from day one · migrations in git and the API under `/api/v1` · tests and evals as the regression gate · backlog and ADRs in the repo.

### Build order
0. 0.1 repo skeleton and CI · 0.1b author metadata and push · 0.2 design system and app shell · 0.2b fixes, demo loop (D19), citation styles (D20) · 0.3 schema and RLS · 0.3b privileged write path (D22) · 0.3c quota governance (D24) and activity (D25) · 0.3d eval provider correction and allowance exposure · 0.4 Google and anonymous sign-in · 0.4b/0.4c close-out · 0.5 first deploy (**Phase 0 closed 2026-12-04**)
1. 1.1 limits and signed direct upload (with D31; **done 2026-12-04**) · 1.2 Modal and Docling parsing · 1.3 section-aware chunking and embeddings · 1.4 live progress
2. **Milestone A:** 2.1 hybrid search SQL · 2.2 LLM client · 2.3 chat with citations · 2.4 PDF highlight · 2.5 eval harness v1 · 2.6 demo workspace · 2.7 guardrails, keep-alive and clean-up
3. 3.1 paper cards and comparison table · 3.2 relevance · 3.3 author-stated and AI-suggested gaps · 3.4 Gap Check
4. **Milestone B:** 4.1 security pass · 4.2 tracing and public eval page · 4.3 "How it works" · 4.4 privacy and delete-account · 4.5 README, ADRs and "How I built it with AI"
5. **Milestone C:** 5.1 wider-literature and DOI/arXiv check · 5.2 BYOK · 5.3 reranker experiment · 5.4 email/password

## Evaluation targets (first guesses; adjust after the first full run)
Retrieval recall@10 ≥ 0.85 · faithfulness ≥ 0.90 · citation accuracy ≥ 0.90 · correct abstention ≥ 0.90 · median time to first token < 4 s (warm). All measured on the production provider (D24d).

## Free-tier facts (checked 2026-11-19 unless noted; re-check before relying on them)
- **Supabase Free:** no card. 500 MB DB, 1 GB storage, 50k MAU, 5 GB egress, 2 projects. Pauses after 7 days of low database activity, and pg_cron only runs while active. Supabase says real requests from the app count and a few a day is usually enough, but not guaranteed; a warning email arrives about a week before a pause (checked 2026-12-01). Default SMTP sends only to team members, 2/hour. Anonymous sign-ins ~30/hour per IP; CAPTCHA via hCaptcha or Turnstile. **Local Auth also limits sign-ups to 30 per 5 minutes, which test suites hit easily.** Logs kept about 1 day (observed 2026-12-04).
- **Supabase CLI 3.2.0** (checked 2026-12-01): `db push` applies the seed only with `--include-seed`. `test db` has a `--remote` flag.
- **Supabase Edge Functions:** built-in gte-small is the only embedding model. 256 MB memory, 150 s wall clock, 2 s CPU per request (one doc page says 200 ms).
- **Groq Free** (org-wide): gpt-oss-120b, gpt-oss-20b and qwen3.8-27b, each 30 RPM, 1K RPD, 8K TPM, 200K TPD. No card. Reported not to train on data.
- **Gemini API Free** (local iteration only): quotas cut Dec 2025; Flash-class only since Apr 2026. Limits shown only in AI Studio. Unpaid data is used to improve Google products, and paid services are required for EEA/CH/UK users.
- **Google OAuth:** in Testing, only 100 listed test users, except basic-scope apps which anyone can use after a warning. "Publish app" opens it to any Google account. The app name shows only after verification. LitLens published 2026-12-04.
- **Vercel Hobby:** free, non-commercial, never bills overage and may pause instead. Functions up to 300 s. Python runtime supports zero-config FastAPI and streaming, 3.12 default with 3.13 and 3.14 supported, 500 MB bundle limit. Cron at most once per day (±59 min), secret sent as `Authorization: Bearer`. Services: beta on all plans; rewrites checked in order, first match wins, no fall-back once routed into a service, the service sees the original path (checked 2026-12-01). Not documented: Python packages from outside a service's folder, uv workspaces, cron with Services (all three work in practice, verified 2026-12-02/04). Runtime logs kept about 1 hour (observed 2026-12-04).
- **Modal:** ~$0.004 per paper parse, so ~1,200 papers/month on $5. No-card credit $5 or $30 (confirm at signup). Workloads stop rather than bill.
- **Langfuse Cloud Hobby:** 50k units/month, 30 days of data, 2 users, no card.
- **Semantic Scholar API:** free key gives 1 RPS; attribution required. **OpenAlex:** free key gives $1/day; ID/DOI lookups free.
- **httpx2** (checked 2026-11-25): Pydantic Services took over stewardship of httpx under this name in May 2026. BSD-3, drop-in, same API. Current 2.16.2; a high-severity vulnerability is reported against 2.0.0, so keep the pin current.
- **PyPI** (checked 2026-12-01): `litlens-core`, `litlens-api`, `litlens-worker` and `litlens` are unregistered.
- **Not used:** Hugging Face Spaces (Docker paid since Jul 2026) · Oracle Always Free (needs a card) · Render Free (512 MB, ~1 min wake) · Cloudflare R2 (needs a card).
- **Competitor:** NotebookLM (now Gemini Notebook) is free with 50 sources per notebook.
- **India DPDP Rules:** notified 13 Nov 2025; compliance window ends 13 May 2027.

## Capacity estimates (to refine)
- One grounded question ≈ 4–5K tokens. No single request can exceed ~8K tokens.
- Three Groq models at 200K TPD each ≈ **600K tokens a day across all users combined**, roughly 120–150 questions. This is what the global ceiling protects.
- One Gap Check ≈ 30K tokens, about six questions.
- The full 60-question eval ≈ 300K tokens, half a day's total budget, which is why it runs weekly rather than nightly (D24d). A 15-question subset ≈ 75K, so the per-PR subset is smaller and path-filtered.
- Paper cards for a full 30-paper library use most of one model's daily budget, so extraction is queued, works from key sections, and spreads across models.
- DB: ~1,500 chunks per full library at ~5 KB per chunk, so ~40–60 full libraries fit in 500 MB.
- **Measured 2026-12-04:** one anon-key read from the API (dub1) to Supabase (Ireland) took 746 ms end to end on a fresh `urllib` connection; Supabase's own upstream time for the same kind of read was ~350 ms. The chat path must reuse connections, or this overhead lands on every question.

## Gotchas to remember
- GitHub Actions schedules in public repos are disabled after 60 days without repo activity. Use the Vercel cron for keep-alive.
- Never mix embeddings from different gte-small runtimes.
- The demo papers need CC BY (or similar) licences; check each arXiv page.
- Push to `likithjayaramgowda/Research_Tool` (D18) with `gh` logged in as likithjayaramgowda, and run `gh` and `git` from the repo folder, never from /tmp.
- Next generates some types only during a build, so a type that exists locally can be missing on a fresh CI checkout.
- Supabase anonymous sign-ins arrive as the `authenticated` role, not `anon`. Use the `is_anonymous` claim.
- Postgres does not index foreign keys automatically, and RLS policies filter on them on every query.
- A table with RLS enabled and no policy is deny-all. Isolation tests pass against it while the feature is completely broken. Mutation-test instead.
- **RLS decides which rows; `GRANT` decides which columns.** An UPDATE policy alone lets a user change every column of a row they own. Restrict columns with `revoke update` plus `grant update (col)`.
- **A policy's `exists (select … from collections …)` runs under the caller's own RLS on `collections`.** If the caller can't see the collection row, the papers rule silently denies.
- **`NULL = NULL` is not true in SQL**, so `owner_id = private.signed_in_uid()` is false for anonymous callers and for the ownerless demo collection. That is what keeps anonymous sessions and the demo out of every write rule.
- **Deleting a `papers` row does not delete its PDF in Storage.** Files have their own policies; delete both. 1.1 deletes the row first, then the file, and sweeps stray files on library load, upload and delete.
- **A signed upload URL keeps working after its paper is deleted** (until it expires, ~2 h), so a stray file can appear; the sweep removes it next time that user visits.
- **Every push to `main` deploys before any hosted migration runs.** Push additive migrations to hosted first (D32).
- **The dev laptop's clock was one hour fast** (NTP off, hardware clock read as local time), so commit times and any times Claude Code reports from that machine before the fix are an hour off. The 2026-12-04 manual cron run was at ~09:57:42 UTC, not 10:57:41.
- **`supabase start` fails on a missing `postgrest:v17.1` image** while `supabase/.temp/rest-version` pins it. Move that file aside.
- Check-and-count must happen in one statement, and **only a concurrency test can prove it did** — the 0.3c mutant that moved the global charge outside the statement was caught by nothing else.
- **A test that asserts a value cannot tell you where the value came from.** The 0.3d mutant that hardcoded the *correct* allowance passed every HTTP test; only swapping the source of truth and re-checking caught it.
- TRUNCATE ignores RLS, so API roles must not have it.
- Test suites that sign up users hit local Auth's 30-per-5-minutes limit fast.
- `supabase test db` runs **every** `.sql` file under `supabase/tests`, and `--remote` points it at the hosted project. Any test that commits must live outside that sweep and refuse to run against a non-local target. A CI test now checks every `.sql` test file rolls back.
- A test that commits to the real database can corrupt it when it fails partway. Guard such tests so they refuse to run outside local or CI.
- The race test reaches the database by Docker container name, `supabase_db_<project_id>` read from `config.toml`; loopback connections skip the password and dblink rejects those.
- A quota ceiling change takes effect the next UTC day, because each day's ceiling is copied onto that day's row for the constraint; changing today's needs a second `UPDATE`.
- `supabase migration new` hangs waiting on stdin when run without a terminal. Pass `</dev/null`.
- The pre-commit pyright hook type-checks the whole working tree, including untracked files, so a rejected commit can leave files staged and the next `git add` can sweep two changes into one commit.
- Next 16 renamed middleware to `proxy.ts`.
- If `SUPABASE_AUTH_CAPTCHA_SECRET` is unset, every sign-in fails with a confusing captcha error rather than an obvious misconfiguration.
- Supabase asks Google for `email profile`, not `openid`. Within D6, and a CI test checks it.
- **httpx2 silences httpx-based instrumentation** unless `httpx2.alias_httpx()` runs before anything imports httpx. This will bite when Langfuse tracing is wired up in 2.2 and 4.2.
- **Test empty and unset secrets separately.** With the cron secret unset, Python built the string "Bearer None", which accidentally passed the endpoint test.
- **Hosted vs local:** hosted Auth settings live in the dashboard, not `config.toml`, so they can drift; the real ceiling is 100 while local tests use 1,000,000; `NEXT_PUBLIC_` values are fixed at build time; an unknown `/api` path returns FastAPI's 404, not a Next.js page; Google's consent screen must be "In production" or only listed test users can sign in; preview deployments aren't on the sign-in redirect allow-list; the cron runs only on production.
- **FastAPI serves `/docs`, `/redoc` and `/openapi.json` by default**, and every `/api/*` path is public under D26. Now off unless `LITLENS_API_DOCS=1`.
- **The Supabase CLI targets the local stack unless given `--remote`**, and hosted changes also need `--yes`. Hosted project ref: `rlklmrpxmuefuoirfybc`.
- **pgTAP is not installed on the hosted project**, so `supabase test db --remote` fails at `plan()`. Don't install it on production; the hosted check is the read-only `supabase/checks/hosted_structure.sql`.
- **`supabase config push` from the repo's `config.toml` would overwrite hosted Auth settings** such as the real Google client id. Push only a scratch config declaring the settings being changed.
- **`NEXT_PUBLIC_` variables missing at build time don't fail the Next build**; the site builds and then 500s on every request.
- **Vercel defaults Python functions to iad1 (Washington)** while Supabase is in Ireland. Now dub1. The region field on a Vercel log record shows where the request entered Vercel (iad1, fra1), not where the function ran.
- **A function that logs nothing is invisible in Vercel Logs**, requests included. The keep-alive now logs one line per run.
- **The Vercel dashboard shows no Cron Jobs page for this project** (Services). Check registration with `vercel crons ls`, trigger with `vercel crons run <path>`, and prove a run from Supabase → Logs → API Gateway (`eval_runs`, 200) or Vercel Logs within the hour.
- **Turnstile shows an interactive checkbox to automated browsers only**; real visitors pass on their own. A scripted demo run stalls by design.
- **A Google account that already has a LitLens user can't be linked to a demo session.** The user is signed in to their existing account and the anonymous user is left orphaned. Test the demo-to-Google upgrade with a never-used Google account, in the same browser window as the demo.

## Backlog
MCP server for querying a library from assistants · Zotero/BibTeX import/export · related-paper suggestions · literature-review outlines · multiple collections per student · figure/equation understanding · history of paper cards and relevance verdicts across prompt versions · persisting anonymous demo answers if the demo ever needs shareable transcripts (D23) · Search Console verification for brand verification (D6) · **session-only uploads for demo visitors** in a private temporary space, never the shared demo (rejected for v1 in D31; costs storage and LLM quota).

## Open items
1. Modal's no-card credit amount ($5 or $30): confirm when the account is created in slice 1.2.
2. ~~The Python version pinned in 0.1.~~ Pinned to 3.12, inside Vercel's 3.12–3.14 (confirmed 2026-12-01).
3. What reference metadata Docling actually returns per paper. The References block (D20) depends on it. Confirm in 1.2 and revisit D20.
4. Nothing stops the service role deleting the demo collection, and the seed lives in a migration that will not re-run. Optional guard: a trigger blocking deletes where `is_demo`.
5. Token accounting (2.2) should move the cap from question counts to tokens, or cap both. Question counts are a proxy; tokens are the real cost unit.
6. The global ceiling needs re-tuning once the weekly eval's real token cost is measured (D24d).
7. `eval_runs` has no `provider` column; add one in 2.5 so published runs can name their provider (D24d).
8. The global ceiling does not see eval traffic, because the harness calls Groq directly rather than through `record_usage`. The LLM client in 2.2 must map genuine provider exhaustion onto the same honest refusal path, so a drained Groq budget never surfaces as a raw provider error.
9. After sign-out the access token stays valid for up to an hour; the refresh token is revoked immediately (ADR 0012). Standard Supabase behaviour, but note it in the 4.1 security pass.
10. ~~Whether Vercel's Python build finds `packages/core`~~ (yes, 2026-12-02) · ~~whether the cron passes through the rewrite~~ (yes, 2026-12-04, 200 from Supabase) · **still unverified:** whether one anon-key read a day is enough activity to stop Supabase pausing.
11. Orphaned anonymous users (a returning user who starts in the demo leaves one behind). Decide in 2.7 whether the clean-up also deletes stale anonymous users.
12. ~~The demo-to-Google upgrade is unproven on production.~~ Verified 2026-12-04: same row became the Google user, count unchanged.
13. **The declared size can lie**, so one user could store up to 30 × 20 MiB = 600 MiB against a 1 GB project. Fix at the start of 1.2: the complete step (status trigger) compares the stored object's real size from `storage.objects` with the declared size and refuses and removes the file if it is larger; the worker re-checks before parsing.
14. **Unfinished uploads count against the limits** until deleted. Remove papers still in `uploading` after the signed URL has expired (~2 h) during the existing library-load sweep (1.2).
15. **The API verifies tokens by calling Supabase Auth** (1.1 decision 12), one extra round trip per request, and uses the standard-library HTTP client with a fresh connection each call. Fine for uploads; before chat (2.2/2.3) switch to local verification against Supabase's public signing keys (D28) and a reused `httpx2` client, or both will land on time to first token.
16. The upload screen states D9's 30-day deletion, but the clean-up is built in 2.7. Acceptable as long as 2.7 ships before 3 January 2027, when the first uploads could reach 30 days.
