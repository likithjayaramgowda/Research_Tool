// The only embedder (architecture v1): Supabase's built-in gte-small, 384 dimensions, for chunks
// now and for questions from slice 2.1. Never mix in embeddings from another gte-small runtime.
//
// POST {"input": ["text", ...]}  ->  {"model": "...", "embeddings": [[384 numbers], ...]}
//
// Who may call it, and how much:
//  * a holder of the project's secret (service-role) key, which today means the worker: up to 16
//    texts at a time, as before;
//  * any signed-in or demo session, with its OWN access token, for one question at a time (slice
//    2.2, so the API can embed a student's question). Anyone can mint a demo session, so this
//    path is deliberately small: exactly one text of at most USER_MAX_CHARS (a question, well
//    under 512 tokens), and every call is charged to that session through record_usage('embedding')
//    BEFORE any work is done: 40 a day signed in, 10 anonymous. A session that is out gets a 429
//    and costs us one database call. verify_jwt is off in config.toml; the checks are here.

import { isServiceCaller } from "./auth.ts";
import { KeyCache, jwksFetcher, verifyUserToken } from "./user_token.ts";

const MODEL = "supabase/gte-small";
// Each request has 2 s of CPU (free tier), so batches stay small; the worker sends fewer.
const MAX_INPUTS = 16;
// Far above 512 tokens of English, low enough that no request can carry megabytes.
const MAX_CHARS = 8000;

// A question: ample for one, far below the model's 512 tokens, too small to be worth stealing.
const USER_MAX_CHARS = 600;

const session = new Supabase.ai.Session("gte-small");
const keys = new KeyCache(jwksFetcher(Deno.env.get("SUPABASE_URL") ?? ""));

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** Is this a valid session token? A Response if not, otherwise null. */
async function admitUser(
  headers: Headers,
  env: Record<string, string>,
): Promise<Response | null> {
  const token = /^Bearer ([A-Za-z0-9_.\-]+)$/.exec(
    headers.get("authorization") ?? "",
  )?.[1];
  if (!token) return reply(401, { error: "not_authorized" });
  let verdict;
  try {
    verdict = await verifyUserToken(token, keys);
  } catch {
    return reply(502, { error: "keys_unavailable" });
  }
  if (verdict === "legacy") {
    // Signed with the old shared secret: only Supabase Auth can say if it is good.
    const answer = await fetch(`${env.SUPABASE_URL}/auth/v1/user`, {
      headers: {
        apikey: env.SUPABASE_ANON_KEY ?? "",
        Authorization: `Bearer ${token}`,
      },
      signal: AbortSignal.timeout(5000),
    }).catch(() => null);
    return answer?.ok ? null : reply(401, { error: "not_authorized" });
  }
  return verdict ? null : reply(401, { error: "not_authorized" });
}

/** Charge one embedding to the caller, as the caller (D22): their token, never a secret key. */
async function chargeUser(
  headers: Headers,
  env: Record<string, string>,
): Promise<Response | null> {
  const answer = await fetch(`${env.SUPABASE_URL}/rest/v1/rpc/record_usage`, {
    method: "POST",
    headers: {
      apikey: env.SUPABASE_ANON_KEY ?? "",
      Authorization: headers.get("authorization") ?? "",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ kind: "embedding" }),
    signal: AbortSignal.timeout(5000),
  }).catch(() => null);
  if (answer?.ok) return null;
  if (answer?.status === 429) return reply(429, { error: "allowance_spent" });
  return reply(502, { error: "usage_unavailable" });
}

Deno.serve(async (request: Request) => {
  if (request.method !== "POST")
    return reply(405, { error: "method_not_allowed" });
  const env = Deno.env.toObject();
  const service = await isServiceCaller(request.headers, env);
  if (!service) {
    const refusal = await admitUser(request.headers, env);
    if (refusal) return refusal;
  }

  let input: unknown;
  try {
    input = (await request.json())?.input;
  } catch {
    return reply(400, { error: "invalid_json" });
  }
  const maxInputs = service ? MAX_INPUTS : 1;
  const maxChars = service ? MAX_CHARS : USER_MAX_CHARS;
  if (
    !Array.isArray(input) ||
    input.length === 0 ||
    input.length > maxInputs ||
    !input.every(
      (text) =>
        typeof text === "string" && text.length > 0 && text.length <= maxChars,
    )
  ) {
    return reply(400, {
      error: "invalid_input",
      max_inputs: maxInputs,
      max_chars: maxChars,
    });
  }
  // The text is checked first, so a malformed call is never charged; a user's call is charged now.
  if (!service) {
    const refusal = await chargeUser(request.headers, env);
    if (refusal) return refusal;
  }

  // One at a time: the CPU budget is per request, and running them together gains nothing here.
  const embeddings: number[][] = [];
  for (const text of input as string[]) {
    embeddings.push(
      (await session.run(text, {
        mean_pool: true,
        normalize: true,
      })) as number[],
    );
  }
  return reply(200, { model: MODEL, embeddings });
});
