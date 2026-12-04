// The only embedder (architecture v1): Supabase's built-in gte-small, 384 dimensions, for chunks
// now and for questions from slice 2.1. Never mix in embeddings from another gte-small runtime.
//
// POST {"input": ["text", ...]}  ->  {"model": "...", "embeddings": [[384 numbers], ...]}
//
// Who may call it: only a holder of the project's secret (service-role) key, which today means
// the worker. Anyone can read the public anon key, and every signed-in or demo session has a
// valid JWT, so "any valid token" would let strangers spend the free CPU and invocation quota.
// verify_jwt is therefore off in config.toml and the check is here. Slice 2.x widens it
// deliberately when the API needs to embed questions.

import { isServiceCaller } from "./auth.ts";

const MODEL = "supabase/gte-small";
// Each request has 2 s of CPU (free tier), so batches stay small; the worker sends fewer.
const MAX_INPUTS = 16;
// Far above 512 tokens of English, low enough that no request can carry megabytes.
const MAX_CHARS = 8000;

const session = new Supabase.ai.Session("gte-small");

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

Deno.serve(async (request: Request) => {
  if (request.method !== "POST") return reply(405, { error: "method_not_allowed" });
  if (!(await isServiceCaller(request.headers, Deno.env.toObject()))) {
    return reply(401, { error: "not_authorized" });
  }

  let input: unknown;
  try {
    input = (await request.json())?.input;
  } catch {
    return reply(400, { error: "invalid_json" });
  }
  if (
    !Array.isArray(input) ||
    input.length === 0 ||
    input.length > MAX_INPUTS ||
    !input.every((text) => typeof text === "string" && text.length > 0 && text.length <= MAX_CHARS)
  ) {
    return reply(400, { error: "invalid_input", max_inputs: MAX_INPUTS, max_chars: MAX_CHARS });
  }

  // One at a time: the CPU budget is per request, and running them together gains nothing here.
  const embeddings: number[][] = [];
  for (const text of input as string[]) {
    embeddings.push((await session.run(text, { mean_pool: true, normalize: true })) as number[]);
  }
  return reply(200, { model: MODEL, embeddings });
});
