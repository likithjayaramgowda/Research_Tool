# 12. Sign-in, demo sessions and the upgrade between them

Date: 2026-11-26
Status: Accepted (slice 0.4)

## Context
D6 gives LitLens Google sign-in with basic scopes only. D8 lets recruiters try a demo without an
account, through an anonymous Supabase session behind Cloudflare Turnstile. D21 says anonymous
sessions have no profile row. D25 asks for one activity ping per session. Slice 0.4 had to turn
these into code without three known failure modes:

- **Intermittent sign-outs.** Supabase refresh tokens are single-use. If a refresh happens and the
  new cookie does not reach the browser, the next request spends a dead token.
- **Rate limits.** Auth allows about 30 anonymous sign-ins per hour per IP, and local Auth allows
  30 password sign-ins per 5 minutes. A test suite that made a session per test would fail for
  reasons unrelated to the code.
- **The upgrade.** A recruiter who tries the demo and then signs in should become a real user
  without losing the session.

## Decision
- **Sessions live in cookies through `@supabase/ssr`.** `proxy.ts` (Next 16's middleware) refreshes
  the session once per navigation and writes new cookies onto both the request and the response,
  with `@supabase/ssr`'s no-store cache headers. Server code verifies the token with
  `getClaims()` and never trusts `getSession()`. Pages check again in a server-side gate; RLS
  stays the real boundary.
- **Google scopes are never configured.** Supabase then asks Google for `email profile`, inside
  D6. A test reads the actual redirect to Google on every CI run.
- **Turnstile guards Auth itself, not just the page.** Captcha is enabled in Auth, so sign-up,
  anonymous sign-in and password sign-in all need a token, and Auth verifies it with
  Cloudflare. Google's OAuth flow is not affected. The Turnstile site key is read at request
  time, so one build can be tested with Cloudflare's always-pass and always-fail test keys.
- **Upgrade by linking, not by signing in again.** A demo session that chooses Google calls
  `linkIdentity`, which keeps the user id, so anything metered against it carries over. This
  needs Auth's manual linking switched on. If that Google account already has a library, Auth
  refuses the link and the sign-in page falls back to a plain sign-in. The demo session is then
  dropped; nothing is lost, because anonymous sessions store nothing (D23).
- **The profile trigger reads the identity.** On the linking path, GoTrue (v2.198) puts Google's
  name only on the new `auth.identities` row and sets `is_anonymous = false` with an update of
  that one column. `handle_new_user` now falls back to the user's own identity for the name.
- **Activity ping: once per session per tab.** The first workspace page calls
  `record_usage('activity')`, keyed by the session id in `sessionStorage`. Navigations and
  reloads reuse the answer. It is not once per account ever: a session can stay signed in for
  weeks, and a daily reader would otherwise look inactive under D9.
- **Tests borrow sessions.** One anonymous session (through the real page and the real widget)
  and one seed-user session are made per e2e run and shared. The seed user signs in with a
  password and stands in for a Google user, because Google cannot run in CI.

## Consequences
- The real Google round trip (consent screen, callback with a real code, linking a real Google
  account) is verified by hand, not in CI. CI covers everything up to the redirect to Google and
  everything Auth does to the database afterwards.
- GoTrue verifies every captcha token with Cloudflare, even the test ones, so the database tests
  and the e2e tests need network access.
- With the Supabase CLI, an unset `env(...)` variable reaches Auth as its literal text, and every
  sign-in then fails as a "captcha" error. A test names this case.
- Access tokens are checked by signature. After sign-out, Auth revokes the refresh token at once,
  but an access token copied out earlier stays valid until it expires (at most an hour).
