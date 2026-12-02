# Deploying LitLens (first deploy, slice 0.5)

The steps that need the owner's own accounts. Everything in the repo is already in place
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
   supabase db push --dry-run        # lists the 8 migrations, nothing else
   supabase db push                  # NEVER add --include-seed: seed.sql has test users
   ```
3. Check in the SQL editor that the seed did not run and the demo collection did:
   ```sql
   select count(*) from public.collections where is_demo;      -- 1
   select daily_ceiling from private.quota_settings;           -- 100 (seed.sql sets 1000000)
   select count(*) from auth.users;                            -- 0
   ```
4. Run the structural tests against the hosted project. Each file rolls back (CI checks this),
   and the race test is not a `.sql` file, so it is not picked up:
   ```sh
   supabase test db --remote
   ```
   Afterwards `select count(*) from auth.users;` must still be 0.

## 2. Google Cloud: the OAuth client
- OAuth consent screen: basic scopes only (`email`, `profile`, `openid`) (D6). Set the
  publishing status to **In production**; in "Testing", only listed test users can sign in,
  and D1 says any Google account can.
- Web client. Authorised JavaScript origin: `<site>`. Authorised redirect URI:
  `https://<ref>.supabase.co/auth/v1/callback`.

## 3. Cloudflare Turnstile: a real widget
- Hostname: the domain of `<site>`. Keep the site key (public) and the secret.

## 4. Supabase Auth settings (dashboard; `config.toml` only configures the local stack)
- URL configuration: Site URL `<site>`; one redirect URL, `<site>/auth/callback**` (the
  same pattern as local `config.toml`; `**` matches the `?next=` query).
- Providers: Google on, with the client id and secret from step 2. Anonymous sign-ins on.
- Manual identity linking on (the demo-to-Google upgrade, ADR 0012).
- Attack protection: CAPTCHA on, provider Turnstile, the secret from step 3.

## 5. Vercel: the project
- Import `likithjayaramgowda/Research_Tool`. Root Directory: the repo root. Framework preset:
  Services (it reads `vercel.json`).
- Environment variables (Production):

  | Name | Value |
  |---|---|
  | `NEXT_PUBLIC_SUPABASE_URL` | `https://<ref>.supabase.co` |
  | `NEXT_PUBLIC_SUPABASE_ANON_KEY` | the anon / publishable key |
  | `NEXT_PUBLIC_SITE_URL` | `<site>` (no trailing slash) |
  | `TURNSTILE_SITE_KEY` | the real site key from step 3 |
  | `CRON_SECRET` | 32 random letters and digits: `openssl rand -hex 16` |
  | `NEXT_PUBLIC_SUPPORT_EMAIL` | the contact email printed on `/privacy` (optional, but set it before the first build; without it the page offers only the GitHub issues link) |

  **No service-role key and no JWT secret** (D22). **Leave `LITLENS_API_DOCS` unset**: the
  API's `/api/docs`, `/api/redoc` and `/api/openapi.json` stay off unless it is exactly `1`. `NEXT_PUBLIC_` values are built into the
  page, so after changing one, redeploy.
- The first deploy gives you `<site>`. If it differs from what you used above, update
  `NEXT_PUBLIC_SITE_URL`, the Google origin, the Turnstile hostname and the Auth URLs, then
  redeploy.

## 6. Check the deployed site
```sh
curl -s <site>/api/v1/health                                    # {"status":"ok"}
curl -s -o /dev/null -w "%{http_code}\n" <site>/api/docs        # 404 (also /api/redoc, /api/openapi.json)
curl -s -o /dev/null -w "%{http_code}\n" <site>/api/nope        # 404, FastAPI's own JSON, not a Next.js page
curl -s -o /dev/null -w "%{http_code}\n" <site>/api/v1/cron/keep-alive    # 401
curl -s -H "Authorization: Bearer $CRON_SECRET" <site>/api/v1/cron/keep-alive  # {"status":"ok"}
```
Then by hand:
- [ ] Google sign-in with a real account lands in the workspace.
- [ ] "Try the demo" passes the real Turnstile and reaches the demo.
- [ ] From a demo session, "Continue with Google" upgrades it (same user id; ADR 0012).
- [ ] Vercel → Settings → Cron Jobs → Run on the keep-alive: the log shows 200. A Next.js 404
      means the cron did not go through the rewrite (ADR 0013, point 2).
- [ ] Next day: the scheduled run shows 200 too.
- [ ] `<site>/privacy` loads and the home page footer links to it (Google requires the home page to
      link the privacy policy).
- [ ] Mobile Lighthouse on `<site>/` and `<site>/sign-in`.
