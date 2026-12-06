# 19. Checking tokens locally, counting tokens used, and embedding a student's question

Date: 2026-12-06
Status: Accepted (slice 2.2). Extends ADR 0012 (sign-in and demo sessions), D22 and D28.

## Context
Three things chat (2.3) needs: the API must know who is calling without a round trip to Supabase
Auth on every request (open item 15); real token use must be recorded (open item 5); and each
question must be embedded with gte-small, the only embedder, which until now answered only the
worker's secret key.

## 1. Local token verification (API)
* **How.** `api/app/tokens.py` checks the signature against the project's **public** signing keys
  (`/auth/v1/.well-known/jwks.json`), plus expiry (5 s leeway), audience `authenticated`, issuer
  `<project>/auth/v1`, required claims (`exp iat sub aud iss`) and `role = authenticated`. The
  algorithm used is the one **the key was published with**, never the one the token claims.
  `is_anonymous` comes from the claim; a missing claim counts as anonymous.
* **Keys.** Cached 10 minutes. A token naming an unknown key id causes **one** refetch and no
  more than one every 30 s, so forged key ids cannot make the API hammer Supabase. If Supabase
  cannot be reached, cached keys keep working; with none cached the API answers `502
  supabase_unavailable` (fail closed, and not "signed out").
* **Dependency:** `PyJWT[crypto]` (MIT; pulls in `cryptography`, Apache-2.0/BSD, and `cffi`),
  API only, never core or worker. Approved by the owner for this purpose.
* **Never `SUPABASE_JWT_SECRET`** (D28): not read, not in the environment, and a test checks the
  source for it.
* **The hosted project needs no switch.** Its JWKS lists an ES256 key (read 2026-12-06), i.e. it
  already has asymmetric signing keys. Which key currently signs new tokens is confirmed by the
  measurement script's output (`scripts/measure_auth.py` prints the algorithm). If a token is
  still signed with the old shared secret (HS256), it is not rejected: the API asks Supabase Auth
  about it exactly as before. That also keeps local development working (local Supabase signs
  with HS256).
* **Not changed:** a signed-out session or deleted user stays valid until the token expires (up
  to an hour; open item 9). Row-level security still decides what any token may touch.
* **Why the local stack is not switched to ES256 in CI.** With asymmetric signing, local PostgREST
  rejects the legacy `anon` and `service_role` keys that the whole isolation suite and the e2e
  suite use; a "must be refused" assertion could then pass for the wrong reason (a 401 from the
  key, not from RLS). Moving the test infrastructure to the new `sb_publishable_`/`sb_secret_`
  keys is its own piece of work. The verifier is instead tested with real ES256 keys and
  signatures it generates (`api/tests/test_tokens.py`), and once against real local ES256 tokens
  (`supabase/tests/isolation/test_token_verification.py`, which runs against either mode).

## 2. Token accounting (`record_usage`)
`record_usage(kind text, amount integer default 1)` is still the **one** security-definer
function (D22): the old function with a second argument, replacing it in the same migration. The
argument says **how much**, never whose; the owner is always `auth.uid()`.
* `input_tokens`, `output_tokens` add `amount` (1 to 50,000 in one call) to the caller's day in
  `usage_daily`. They are **recorded, not metered**: allowances stay in questions (D24a) and the
  global ceiling is untouched. One statement does the add, so concurrent calls lose nothing (a
  race test: 20 simultaneous adds of 100 give exactly 2000).
* Questions, Gap Checks, `embedding` and `activity` accept only `amount = 1`.
* Anonymous sessions are recorded the same way (D21, D23). The API writes the numbers after the
  answer (`api/app/usage.py`), with the user's own token, and a failed tally is logged, never
  raised: a good answer must not become an error.
* **Why not meter tokens now.** The decision (open item 5) is to cap questions *and later*
  tokens. With real numbers in `usage_daily` the weekly evaluation and the first week of use can
  say what the cap should be. A user can inflate only their own counter, and nothing reads it as
  a quota yet; when it does, the per-call cap and the global view need revisiting.

## 3. Embedding a student's question
* **Path.** `embed` still takes the secret key (worker: up to 16 texts). It now also takes **a
  session's own access token** for **one text of at most 600 characters** (a question, far under
  512 tokens). Signed-in and anonymous sessions are both allowed.
* **How this stops it being a free embedding service.** Anyone can make an anonymous session, so
  a valid token alone proves little. Every user call is therefore **charged to that session**
  through `record_usage('embedding')` before any work is done: **40 a day signed in, 10 a day
  anonymous**, checked and counted in one statement, with a 429 when spent. A malformed call (a
  batch, a long text) is refused before it is charged. A user cannot raise the cap: the function
  takes no user id, and the charge is made with the user's own token. The cost of an abusive
  session is bounded at 10 or 40 embeddings a day, and a refused call costs us one database call.
  Making many anonymous sessions is limited by Supabase Auth (about 30 an hour per IP, plus
  Turnstile); that limit, not this one, is what bounds a determined abuser, and it is the same
  limit that protects every other surface.
* **Verification.** The function verifies the token itself with Web Crypto against the same
  public keys (`supabase/functions/embed/user_token.ts`; no library), with the same checks and
  the same key-cache rules as the API. A legacy (HS256) token is checked by asking Auth.
* **Allowances chosen:** four times the question allowance (one embedding per question, with
  room for retries). They live in `private.daily_allowance`, next to the others.

## Rejected
* Verifying inside the database or by forwarding the token to Postgres for every request: a round
  trip again.
* A second function for token recording or for embedding charges: a second security-definer
  function (D22 forbids it).
* Charging the embedding to the question allowance: the API would charge twice, and a direct
  caller could not be told apart from a chat question.
* Making embed accept any valid token with no charge: a free embedding service for anyone.
