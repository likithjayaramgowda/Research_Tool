# Deploying LitLens (first deploy, slice 0.5)

The steps that need the owner's own accounts. **The owner is Likith Jayaram Gowda (D16): he owns
the Vercel, Supabase, Google Cloud and Cloudflare accounts and does every manual dashboard step
below.** An agent only runs the CLI parts, and never types or prints a secret value. Everything in the repo is already in place
(`vercel.json`, the keep-alive endpoint, CI). Free tiers only, and no card anywhere (D2): if any
screen asks for a card, stop.

Do these in order. `<ref>` is the Supabase project ref; `<site>` is the Vercel production URL,
for example `https://litlens.vercel.app`.

## 0. Log the CLIs in (needed before an agent can run steps 1 and 5)
On the machine that will run the commands (found missing on 2026-12-01: no Vercel CLI, and the
Supabase CLI had no access token):
```sh
npm install -g vercel@latest         # then: vercel login
supabase login
vercel whoami                        # prints the account
supabase projects list               # shows the LitLens project
```
Then, from the repo root, link both to the **LitLens** project (not any other):
```sh
supabase link --project-ref <ref>    # writes supabase/.temp/project-ref
vercel link                          # writes .vercel/project.json; both folders are git-ignored
```
**Supabase CLI 3.2.0 targets the LOCAL stack unless you pass `--remote`** (`db push`, `db query`,
`test db`, `config diff` all do), and hosted changes need `--yes` because the CLI cannot prompt in
agent mode. **Every hosted command in this file carries `--remote` (and `--yes` where it changes
something)**; read the `Target:` line it prints first.
(`vercel link` in CLI 68 writes `.vercel/repo.json`, not `project.json`.)
Secret values are typed into the Vercel and Supabase dashboards, never into a terminal or a chat.
`vercel env ls` lists variable names only, which is how to check them without exposing values.

## 1. Supabase: create the project and push migrations
1. Create a free project. Note the ref, the URL, the anon (publishable) key, and the database
   password. **Do not copy the service-role key anywhere** (D22): nothing deployed needs it
   until the worker in slice 1.2, and that goes in Modal.
2. From the repo root:
   ```sh
   supabase login
   supabase link --project-ref <ref>
   supabase db push --remote --dry-run        # Target: Research_Tool; lists the migrations not yet applied (14 on a new project)
   supabase db push --remote --yes            # NEVER add --include-seed: seed.sql has test users
   ```
   db push / migration up: confirm --remote in the command before running.
3. Check in the SQL editor that the seed did not run and the demo collection did:
   ```sql
   select count(*) from public.collections where is_demo;      -- 1
   select daily_ceiling from private.quota_settings;           -- 100 (seed.sql sets 1000000)
   select count(*) from auth.users;                            -- 0
   ```
4. **`supabase test db --remote` does not work, because pgTAP is absent on the hosted project**
   (CLI 3.2.0, checked 2026-12-02): every file stops at `select plan(n)` with "function plan(integer)
   does not exist". It is harmless (the files roll back, the guard test in CI proves that, and row
   counts were identical before and after), but it proves nothing. **Do not install pgTAP or any
   other extension on the hosted database to make it work.** The hosted check is
   [`supabase/checks/hosted_structure.sql`](../supabase/checks/hosted_structure.sql): 26
   structural assertions mirroring the pgTAP files, as one read-only SELECT:
   ```sh
   supabase db query --remote --read-only -f supabase/checks/hosted_structure.sql   # 26 rows, all ok = true
   ```
   Whatever you run, take a row-count snapshot first and compare afterwards.

## 2. Google Cloud: the OAuth client
- OAuth consent screen: basic scopes only (`email`, `profile`, `openid`) (D6). Set the
  publishing status to **In production**; in "Testing", only listed test users can sign in,
  and D1 says any Google account can.
  The app was published on 2026-12-04 ("In production"). **Brand verification is not done:**
  Google says the home page domain isn't verified to the owner.
- Web client. Authorised JavaScript origin: `<site>`. Authorised redirect URI:
  `https://<ref>.supabase.co/auth/v1/callback`.

## 3. Cloudflare Turnstile: a real widget
- Hostname: the domain of `<site>`. Keep the site key (public) and the secret.

## 4. Supabase Auth settings (`config.toml` only configures the local stack)
**Never `supabase config push` the repo's `config.toml`**: it declares local test values
(`site_url`, a placeholder Google client id) and would overwrite the real ones. `config push` only
changes properties its file *declares*, so push a scratch config that declares just what you mean
to change, preview it with `supabase config diff --remote --workdir <scratch>` first, and check
afterwards that nothing else moved (done in slice 0.5b for the three non-secret settings below).
The scratch folder has its own `supabase/config.toml` containing only the `[auth]` keys to change,
and every call is `supabase config diff --remote --workdir <scratch>` then
`supabase config push --remote --yes --workdir <scratch>`. Never run `config push` without `--workdir`.
The CAPTCHA cannot be switched on this way: the CLI requires the Turnstile secret
(`auth.captcha.secret`) whenever it is enabled, so Likith did that one in the dashboard.
**Order matters: enable the CAPTCHA first, anonymous sign-ins second.** Anonymous sign-ins
without Turnstile would leave the demo open to bot sign-ups (D8).
State on 2026-12-02: site URL, the redirect list and manual linking were set from the CLI; Likith
enabled the CAPTCHA (Turnstile, real secret) in the dashboard. Anonymous sign-ins were read back as OFF during slice 0.5d, then Likith switched them on; a second read-back
(`supabase config diff --remote`, `/auth/v1/settings`) showed them on, with the CAPTCHA, Google, manual
linking, site URL and redirect list all matching.
- URL configuration: Site URL `<site>`; one redirect URL, `<site>/auth/callback**` (the
  same pattern as local `config.toml`; `**` matches the `?next=` query).
- Providers: Google on, with the client id and secret from step 2. Anonymous sign-ins on.
- Manual identity linking on (the demo-to-Google upgrade, ADR 0012).
- Attack protection: CAPTCHA on, provider Turnstile, the secret from step 3.

## 5. Vercel: the project
- Import `likithjayaramgowda/Research_Tool`. Root Directory: the repo root. Framework preset:
  Services (it reads `vercel.json`). The build runs on **Node 26.x** (the project's Node setting;
  CI uses 22 for lint and unit tests only).
- **Every push to `main` deploys to production** (GitHub integration). There is no staging step, so
  CI must be green before you push. Other branches get preview deployments.
- **Region: `dub1` (Dublin)**, set by `"regions": ["dub1"]` in `vercel.json`, next to the Supabase
  project (West EU, Ireland). Without it the functions ran in `iad1` (Washington). Confirm in the
  deployment output (`vercel inspect <url>` lists the function region), not only in the file.
- Environment variables, **Production only** (not Preview), set by Likith in the dashboard:

  | Name | Type | Value |
  |---|---|---|
  | `NEXT_PUBLIC_SUPABASE_URL` | Config | `https://<ref>.supabase.co` |
  | `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Config | the anon / publishable key |
  | `NEXT_PUBLIC_SITE_URL` | Config | `<site>` (no trailing slash) |
  | `NEXT_PUBLIC_SUPPORT_EMAIL` | Config | the contact email printed on `/privacy` |
  | `TURNSTILE_SITE_KEY` | Secret | the real site key from step 3 |
  | `CRON_SECRET` | Secret | 32 random letters and digits: `openssl rand -hex 16` |

  The types are intentional, so do not change them. `TURNSTILE_SITE_KEY` is Secret because Vercel
  refused to save it as Config; a Secret is still readable by the build and at runtime, which is
  all this app needs (the site key is public anyway once rendered into the sign-in page).
  **No service-role key and no JWT secret** (D22). **Leave `LITLENS_API_DOCS` unset**: the API's
  `/api/docs`, `/api/redoc` and `/api/openapi.json` stay off unless it is exactly `1`.
- **The build checks the variables.** On a Vercel production build (`VERCEL_ENV=production`),
  `apps/web/next.config.ts` calls `assertProductionEnv` (`apps/web/src/lib/required-env.ts`). If any
  of the six names above is missing or empty the build fails, naming each one (never a value), and
  the previous deployment stays live. Preview, local and CI builds skip it, because the variables
  are Production only. Before this check, a missing variable shipped a site that returned 500 on
  every page. `NEXT_PUBLIC_` values are baked in at build time, so **after changing one, redeploy**
  (`vercel deploy --prod`, or push to `main`). Check names with `vercel env ls` (names only).
  `NEXT_PUBLIC_SUPPORT_EMAIL` used to be optional; it is now required in production.
- **Groq (slice 2.2, ADR 0018).** The API's only language-model provider (D5). Likith does these
  steps himself; nobody pastes the key into chat, a file in the repo, or a terminal that logs it.
  1. Go to `console.groq.com`, sign in, and make sure the organisation is on the **Free** plan.
     **If anything asks for a payment card, stop and tell Claude (D2).** The free plan needs none.
  2. API Keys, then Create API Key. Copy it once; Groq shows it only at creation.
  3. Vercel, Project Settings, Environment Variables: name `GROQ_API_KEY`, environment
     **Production** only, type **Secret** (sensitive), value the key. Then **redeploy**
     (`vercel deploy --prod` or a push to `main`); a variable added after a build is not seen by it.
  4. Locally, for the opt-in smoke test only: put `GROQ_API_KEY=...` in your own git-ignored
     `.env` (the repo's `.env.example` lists the name, never a value).
  If the key leaks, delete it in the Groq console and create another; nothing else holds a copy.
  The limits and the model order are in ADR 0018. The variable is not part of the build check
  above: a missing key only disables live questions (the API answers `not_configured`).
- The first deploy gives you `<site>`. If it differs from what you used above, update
  `NEXT_PUBLIC_SITE_URL`, the Google origin, the Turnstile hostname and the Auth URLs, then
  redeploy.

### Slice 2.2: hosted steps, in this order (D32)
1. `supabase db push --yes` applies `20261206130000_record_usage_amount.sql`. It is additive: the
   old one-argument calls keep working because `amount` defaults to 1.
2. `supabase functions deploy embed` publishes the widened `embed` function (it needs the new
   `embedding` kind from step 1). The worker's calls (secret key, batches) are unchanged.
3. Push to `main`.
4. Add `GROQ_API_KEY` (above) and redeploy.

## 6. Check the deployed site
```sh
curl -s <site>/api/v1/health                                    # {"status":"ok"}
curl -s -o /dev/null -w "%{http_code}\n" <site>/api/docs        # 404 (also /api/redoc, /api/openapi.json)
curl -s -o /dev/null -w "%{http_code}\n" <site>/api/nope        # 404, FastAPI's own JSON, not a Next.js page
curl -s -o /dev/null -w "%{http_code}\n" <site>/api/v1/cron/keep-alive    # 401
curl -s -H "Authorization: Bearer $CRON_SECRET" <site>/api/v1/cron/keep-alive  # {"status":"ok","cleanup":"started"}
```
Then by hand:
- [ ] The web pages load. **If every page returns 500, a `NEXT_PUBLIC_SUPABASE_*` variable is missing**
      (the request proxy throws on every page); `vercel env ls` lists names only.
- [ ] Google sign-in with a real account lands in the workspace.
- [ ] In the workspace: upload a small PDF, see "Uploaded, waiting to be processed" (with the
      worker deployed, the stages move on to "Ready"), delete it, and confirm in Supabase that the
      `papers` row, its `chunks` and the Storage object are all gone. A non-PDF and a
      file over 20 MB are refused.
- [ ] "Try the demo" passes the real Turnstile and reaches the demo.
- [ ] From a demo session, "Continue with Google" upgrades it (same user id; ADR 0012).
- [ ] The cron is registered: `vercel crons ls` lists `/api/v1/cron/keep-alive`, `0 6 * * *`.
      (The owner's dashboard has no Cron Jobs page for this project.)
- [ ] Trigger it once: `vercel crons run /api/v1/cron/keep-alive`, then check the run (see "Check a
      cron run" below).
- [ ] Next day: check the scheduled run the same way.
- [ ] `<site>/privacy` loads and the home page footer links to it (Google requires the home page to
      link the privacy policy).
- [ ] Mobile Lighthouse on `<site>/` and `<site>/sign-in`.

## 7. The worker on Modal (slices 1.2 to 1.4, ADR 0015)

Modal's Starter plan gives $1 a month of credit with no card (confirmed by the owner when signing
up, 2026-12-06). **D2 forbids a card: if Modal asks for one, at any step, stop.** When the credit
runs out, Modal stops work rather than billing. A paper sent in that state waits at "Uploaded" and
says processing is paused until next month's allowance; it starts when the credit renews. Without
the worker, uploads still work.

The migrations (section 1, D32) go first. Then the `embed` function, which does not need Modal:
```sh
supabase functions deploy embed --project-ref <ref>      # config.toml sets verify_jwt = false:
                                                         # the function checks the secret key itself
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://<ref>.supabase.co/functions/v1/embed   # 401
```

Then Modal, from the repository root:

1. Sign up at modal.com (Starter plan). **Stop if it asks for a card.** Note the free credit it
   shows (open item 1).
2. `uv run modal token new` (opens the browser, saves a token in `~/.modal.toml`).
3. In the Modal dashboard, Secrets, create a secret named exactly **`litlens-supabase`** with two
   keys, `SUPABASE_URL` (`https://<ref>.supabase.co`) and `SUPABASE_SERVICE_ROLE_KEY` (Supabase →
   Project Settings → API keys: the `service_role` or secret key). Type it in the dashboard. From a
   terminal instead, so the key never lands in shell history:
   ```sh
   read -rsp "Service role key: " K && echo && \
     uv run modal secret create litlens-supabase SUPABASE_URL=https://<ref>.supabase.co \
     SUPABASE_SERVICE_ROLE_KEY="$K"; unset K
   ```
   This key goes **nowhere else**: not Vercel, not the repo, not a chat (D22).
4. If the plan offers a spending limit (Usage and Billing), set it as low as it allows.
5. Deploy: `uv run modal deploy -m litlens_worker.app`. The first build takes several minutes. It
   prints the URL of `wake`.
6. Create a **proxy auth token** (workspace Settings → Proxy Auth Tokens). It gives a token id and
   a secret. Check the door is shut: `curl -s -o /dev/null -w "%{http_code}\n" -X POST <wake url>`
   must print 401.
7. In Vercel, Production only, add `WORKER_WAKE_URL` (the `wake` URL), `WORKER_WAKE_KEY` (token id)
   and `WORKER_WAKE_SECRET` (token secret, as Secret), then redeploy.

Redeploy the worker (step 5) whenever `worker/` or `packages/core/` changes: a push to `main` does
**not** deploy it. After a dependency change, regenerate `worker/modal-requirements.txt`:
```sh
uv export --package litlens-worker --extra parse --no-dev --no-emit-workspace --no-hashes \
  --no-header --no-annotate --locked > worker/modal-requirements.txt
```

## 8. Checking a paper on production
In the Supabase SQL editor:
```sql
select id, original_filename, status, progress, error, page_count, title, year, doi
  from public.papers order by created_at desc limit 10;

select kind, is_reference, count(*), min(page_start), max(page_end),
       embedding_model, chunker_version, count(embedding) as with_vector
  from public.chunks where paper_id = '<paper id>'
 group by kind, is_reference, embedding_model, chunker_version;

select ordinal, section, kind, page_start, left(text, 120), bboxes -> 0
  from public.chunks where paper_id = '<paper id>' order by ordinal limit 20;

select msg_id, read_ct, vt, message ->> 'paper_id' from pgmq.q_parse_jobs;   -- waiting or held jobs
```
Fill missing authors and year without re-processing (ADR 0017; deploy the worker first).
`uv run modal run -m litlens_worker.app::refresh_metadata` is a **dry run**: it logs each paper id
and the fields it would fill, and writes nothing. Add `--write` to fill them. Either way only empty
fields are touched.

Run a paper again (it replaces its chunks):
`select pgmq.send('parse_jobs', jsonb_build_object('paper_id', '<paper id>'));`

Logs: Modal dashboard → the app `litlens-worker` → the function. Lines name paper ids, stages,
counts and error types, never text or keys. The API logs `wake failed` or `wake answered <n>` in
Vercel if the poke did not get through.

| Symptom | Look at |
|---|---|
| Stays "Uploaded" over 30 minutes | Is the app deployed? Backstop runs in Modal (every 30 minutes); the queue row; the secret's name |
| Starts only after minutes | The three `WORKER_WAKE_*` values (the backstop is covering for the poke) |
| Stuck on one stage | A killed container: the job returns after 20 minutes |
| `processing_failed` | The function's logs: the error type for each attempt |

**On a laptop instead** (local Supabase only; it refuses any other host):
`uv run python -m litlens_worker.local --watch`. For Docling, first
`uv sync --all-packages --extra parse`.

## 9. The demo library (slice 2.6, ADR 0022)
Only the worker writes the demo (D31). Both steps below are run by hand and change **production**.

**Topics (D40).** The demo has several topics. The first is `rag`; the others are created by
migrations, empty and unpublished (`20261215090000_demo_topics.sql`: `exoplanets`, `remote-work`).
A paper's list entry names its topic in a `topic` field; without one it is in `rag`. Every
command below takes `--topic <slug>` and means `rag` without it. A topic is shown on `/demo`
only after `update public.collections set published = true where slug = '<slug>'`, which is the
last step, after its answers have been read by a person.

**Papers.** List each one in `apps/web/src/lib/demo/papers.json` (arXiv ID, version, title, licence
URL, SHA-256 of the PDF, topic) after checking its licence on its arXiv page (CC BY only, D14).
Put the PDFs in one folder, named `<arxiv id><version>.pdf`, then:
```sh
uv run modal run -m litlens_worker.app::demo_add --folder <folder> --topic exoplanets
```
A file whose SHA-256 is not the listed one is refused. A paper already `ready` is left alone (its
title and arXiv ID are still set from the list), so published answers keep their passages. If it reports authors or year not from arXiv (arXiv was
slow), run `refresh_metadata` (section 8: dry run first), then `demo_add` again to check.

**Answers.** Edit the topic's `questions.json` (`docs/demo/` for `rag`, `docs/demo/<slug>/` for the
others). An entry is the question's words, or `{"question": "...", "papers": ["<arXiv id>", ...]}`
to name papers with @ as a student would: the places are then split evenly between them, and each
one's closest passage must be close enough (D37), exactly as in the live API. Then, **at night only** (the live site shares Groq's daily quota, and a draft spends
about 6,000 tokens a question):
```sh
set -a; . ./.env.local; set +a                       # GROQ_API_KEY
uv run python scripts/demo_answers.py --topic exoplanets draft          # or --only 3,5
```
Read the topic's `review-sheet.md`: every sentence beside the passages it cites. Publish only what
a person approved (open item 19); `--without` drops single sentences:
```sh
uv run python scripts/demo_answers.py --topic exoplanets publish --approved 1,2,5 --without 2.3
```
`publish` replaces that topic's published answers (the others are untouched) with the ones given, in one transaction. A demo paper
that published answers cite is refused processing, even with `--again`, because its passages
would get new ids. To reprocess one, first publish a set that does not cite it.

**First release with migration `20261208090000`** (D32: database first, before any push):
`supabase db push`, then deploy the worker (section 7), then `demo_add` (sets each demo paper's
arXiv ID; no reprocessing), then publish. `refresh_metadata` (dry run first) fills the arXiv ID
of earlier uploads.

Search timing on the hosted demo (read only):
`supabase db query --remote -f supabase/checks/hybrid_search_timing_demo.sql`

## 10. The daily clean-up and the site's caps (slice 2.7, ADR 0025)

The daily cron asks the worker to delete what has been unused too long. **Deploy the worker
before the web and API** (`uv run modal deploy -m litlens_worker.app`), so the poke finds the
function. No new environment variable is needed: it uses the wake endpoint's.

See what a run would delete, without deleting anything:

```
uv run modal run -m litlens_worker.app::clean_up --dry-run
```

A real run by hand is the same command without `--dry-run`, or `vercel crons run
/api/v1/cron/keep-alive`. The counts are in Modal's logs for `clean_up`
(`uv run modal app logs litlens-worker`).

The caps (100 papers a month, 40 of them per student, 25 libraries) are one row, changed with
SQL in the Supabase editor (the 40 is also written in the refusal text, ADR 0025):

```sql
update private.quota_settings
   set monthly_parse_cap = 100, student_parse_cap = 40, active_library_cap = 25;
select * from private.parse_month;  -- papers sent for processing, by month
select month, count(*) as students, max(papers) as most from private.parse_student_month
 group by month order by month;
```

## 11. Delete my account (slice 4.4, ADR 0027)

In this order (D32):

1. `supabase db push --yes` (migration `20261216090000_account_deletion`, additive).
2. `supabase db query --remote --read-only -f supabase/checks/hosted_structure.sql`: every row ok.
3. `uv run modal deploy -m litlens_worker.app` (adds `delete_accounts`; the wake endpoint learns
   `?delete=true`).
4. Push `main`.

The worker's logs show one `deletion:` line with counts for each run that had something to do.

The any-word search (`20261218090000_hybrid_search_any_word`, ADR 0020) is the same routine:
`supabase db push --yes`, the structure check (36 rows ok), then push `main`. Nothing else deploys.

The tie-break (`20261222090000_hybrid_search_tie_break`, ADR 0020) is the same routine, with
`supabase db push --remote --yes` (without `--remote` it targets the local stack and says "up to
date") and the structure check at 37 rows ok. It changes only which of several equally good passages
comes first, so a published demo answer is untouched; a redraft could receive a different passage
for 6 of the 19 questions.

The follow-up (a sign-in within the last 15 minutes) is one more additive migration,
`20261217090000_deletion_needs_recent_sign_in`: `supabase db push --yes`, the structure check, then
push `main`. The worker does not change.

## Check a cron run
- **Supabase → Logs → API Gateway**, filtered to pathname `eval_runs`: a GET with status 200 means
  the run went through the rewrite, passed the secret check and reached the database.
- **Vercel → the project → Logs**, once the keep-alive's logging (added 2026-12-04) is live: an INFO
  line `keep-alive ok: eval_runs read took <n> ms`, or a WARNING `keep-alive refused: secret check
  failed`. Neither line contains the secret or the header. A 503 or 502 writes neither line.
- **Logs are kept only briefly:** about 1 hour on Vercel Hobby and about 1 day on Supabase Free.
  Check soon after the run (06:00 UTC, ±59 minutes).
- **Confirmed working:** the scheduled run on 2026-12-04 at 06:55:56 UTC reached Supabase with
  status 200 (from AWS Dublin, publishable key). Registration was confirmed by `vercel crons ls`
  and the Vercel API.

## Troubleshooting
Problems met during the first deploy (2026-12-02), and what fixed them.

- **The Turnstile widget says "Invalid sitekey".** `TURNSTILE_SITE_KEY` in Vercel holds the wrong
  value, often the *secret* pasted into the site-key field. The site key is about 24 characters and
  is meant to be public; the secret belongs only in Supabase (Authentication → Attack Protection).
  Fix the variable and redeploy. **If a secret ever went into `TURNSTILE_SITE_KEY`, rotate the
  Turnstile secret** in Cloudflare and enter the new one in Supabase, because the site key is
  printed into the sign-in page for everyone.
- **Google sign-in ends with "Unable to exchange external code".** Open the Supabase dashboard →
  Logs → Auth logs, filter by **Auth** and **Error**, and look for the failing `/callback` entry.
  `oauth2 ... invalid_client ... The provided client secret is invalid` means the Google client
  secret saved in Supabase (Authentication → Sign In / Providers → Google) does not match the
  Google client. In Google Cloud, add a fresh client secret, copy it with the **copy icon** (it
  starts with `GOCSPX-`; selecting it by hand tends to miss a character or add a space), and paste
  it into Supabase with nothing before or after it.
- **A variable change has no effect.** Values are fixed at build time (every `NEXT_PUBLIC_` one is
  built into the pages, and Secret ones are read at build and runtime of that deployment), so
  **redeploy after any variable change** (`vercel deploy --prod`, or push to `main`).
- **Where the logs live.** Auth: Supabase → Logs → Auth (filters: Auth, Error; search the path
  `/callback` for sign-in problems or `/signup` for anonymous sessions). API and web: Vercel →
  the project → Logs (filter by path, e.g. `/api/v1/cron/keep-alive`). `vercel logs` from the CLI
  returned nothing in slice 0.5b, so use the dashboard.
- **Anonymous sign-ins return `captcha_failed`.** That is correct for a request without a Turnstile
  token (D8). If the page's own button fails, check the two bullets above and the Supabase CAPTCHA
  setting.
- **A scripted browser cannot start the demo.** Turnstile shows an interactive "Verify you are human"
  checkbox to automated browsers (Playwright and similar), so "Try the demo" stays disabled until a
  person ticks the box. That is by design (D8), not a deploy fault: a headless run that stalls there
  proves the widget loaded without error. Run the demo by hand on production, once, to save the
  anonymous sign-in quota.

## 12. Find papers (slice D44, ADR 0030)

Not deployed yet. When the owner approves, in this order (D32): the migration
`20261230100000_find_papers` goes to hosted first (`supabase db push --remote --yes`, then the
structure check), then the three server-only values are set in Vercel, then push `main`.

| Name | What it is | Without it |
|---|---|---|
| `OPENALEX_API_KEY` | A free key from openalex.org. Server only, a Vercel secret. | Searching still works on OpenAlex's small keyless budget; adding an OpenAlex-hosted PDF is switched off (the content service needs the key). |
| `SEMANTIC_SCHOLAR_API_KEY` | A free key from Semantic Scholar. Server only. | "Similar papers" is hidden. |
| `PAPER_CACHE_SECRET` | A long random string you make up (`openssl rand -hex 32`). Server only. Signs the shared search cache. | No cache: every search goes to the source. |

None of them is ever sent to the browser, logged, or put in an address the browser sees. Changing
`PAPER_CACHE_SECRET` is safe: old cache rows no longer check and are ignored for a day.

Terms to read before turning it on for real visitors: Semantic Scholar's API licence (attribution to
"Semantic Scholar" is shown; whether this site counts as a compatible platform is the owner's call),
OpenAlex's terms of service, and arXiv's API terms (one request every three seconds site-wide, kept by
`take_source_turn`; the arXiv thanks line is shown on arXiv-sourced answers).
