// Is this request from a holder of the project's secret key?
//
// Supabase puts the keys in the function's environment: SUPABASE_SERVICE_ROLE_KEY (the legacy
// JWT) and, on projects with the newer keys, SUPABASE_SECRET_KEYS (a JSON object of
// name -> sb_secret_... value). Either may be what the caller holds.

export function secretKeys(env: Record<string, string>): string[] {
  const keys = [env.SUPABASE_SERVICE_ROLE_KEY];
  try {
    const named: unknown = JSON.parse(env.SUPABASE_SECRET_KEYS ?? "{}");
    if (named && typeof named === "object") keys.push(...Object.values(named));
  } catch {
    // Not JSON: no extra keys. Fails closed.
  }
  // An empty or missing variable must never match an empty header.
  return keys.filter((key): key is string => typeof key === "string" && key.length >= 20);
}

async function digest(text: string): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
}

/** Compares digests in fixed time, so the answer's timing says nothing about the key. */
async function same(a: string, b: string): Promise<boolean> {
  const [x, y] = await Promise.all([digest(a), digest(b)]);
  let difference = 0;
  for (let i = 0; i < x.length; i++) difference |= x[i] ^ y[i];
  return difference === 0;
}

export async function isServiceCaller(
  headers: Headers,
  env: Record<string, string>,
): Promise<boolean> {
  const bearer = /^Bearer (.+)$/.exec(headers.get("authorization") ?? "")?.[1];
  const offered = [bearer, headers.get("apikey")].filter((value): value is string => !!value);
  let allowed = false;
  for (const key of secretKeys(env)) {
    for (const value of offered) allowed = (await same(value, key)) || allowed;
  }
  return allowed;
}
