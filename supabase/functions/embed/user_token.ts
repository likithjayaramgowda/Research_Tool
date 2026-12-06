// Checking a user's access token inside the Edge Function, against the project's PUBLIC signing
// keys (the same idea as the API's api/app/tokens.py; ADR 0019). No library: ES256 is a
// signature over "header.payload" that Web Crypto can verify directly. The shared JWT secret is
// never used or held (D28).
//
// A token signed with the old shared secret (HS256) cannot be checked without that secret, so it
// is reported as "legacy" and the caller asks Supabase Auth instead (see index.ts).

export type UserClaims = { sub: string; isAnonymous: boolean };
export type Verdict = UserClaims | "legacy" | null;
export type Jwk = JsonWebKey & { kid?: string; alg?: string };
export type FetchKeys = () => Promise<Jwk[]>;

const TTL_MS = 10 * 60 * 1000;
const MIN_REFETCH_MS = 30 * 1000;
const LEEWAY_S = 5;

function base64urlToBytes(text: string): Uint8Array<ArrayBuffer> {
  const padded = text
    .replace(/-/g, "+")
    .replace(/_/g, "/")
    .padEnd(Math.ceil(text.length / 4) * 4, "=");
  const binary = atob(padded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

function json(text: string): Record<string, unknown> | null {
  try {
    const value: unknown = JSON.parse(
      new TextDecoder().decode(base64urlToBytes(text)),
    );
    return value && typeof value === "object" && !Array.isArray(value)
      ? (value as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

/** One key cache per project: refetched after the TTL, or once per 30 s for an unknown key id. */
export class KeyCache {
  private keys: Jwk[] = [];
  private fetchedAt = -Infinity;
  private refetchedAt = -Infinity;
  fetches = 0;

  constructor(
    private readonly fetchKeys: FetchKeys,
    private readonly now: () => number = Date.now,
  ) {}

  private async refresh(): Promise<void> {
    this.fetches++;
    const at = this.now();
    try {
      this.keys = await this.fetchKeys();
    } catch (error) {
      if (this.keys.length === 0) throw error;
      this.fetchedAt = at - TTL_MS + 60_000; // keep the keys we have; try again in a minute
      return;
    }
    this.fetchedAt = at;
    this.refetchedAt = at;
  }

  async find(kid: string): Promise<Jwk | undefined> {
    if (this.now() - this.fetchedAt >= TTL_MS) await this.refresh();
    const found = () =>
      this.keys.find((k) => k.kid === kid && k.alg === "ES256");
    if (found()) return found();
    if (this.now() - this.refetchedAt >= MIN_REFETCH_MS) {
      this.refetchedAt = this.now();
      await this.refresh();
    }
    return found();
  }
}

export async function verifyUserToken(
  token: string,
  cache: KeyCache,
  nowSeconds: number = Math.floor(Date.now() / 1000),
): Promise<Verdict> {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  const header = json(parts[0]);
  const payload = json(parts[1]);
  if (!header || !payload) return null;
  if (header.alg === "HS256") return "legacy";
  if (header.alg !== "ES256" || typeof header.kid !== "string") return null;

  const jwk = await cache.find(header.kid);
  if (!jwk) return null;
  let signature: Uint8Array<ArrayBuffer>;
  try {
    signature = base64urlToBytes(parts[2]);
  } catch {
    return null;
  }
  const key = await crypto.subtle.importKey(
    "jwk",
    jwk,
    { name: "ECDSA", namedCurve: "P-256" },
    false,
    ["verify"],
  );
  const signed = new TextEncoder().encode(`${parts[0]}.${parts[1]}`);
  if (
    !(await crypto.subtle.verify(
      { name: "ECDSA", hash: "SHA-256" },
      key,
      signature,
      signed,
    ))
  ) {
    return null;
  }

  const { exp, iat, aud, iss, role, sub } = payload;
  if (typeof exp !== "number" || exp + LEEWAY_S < nowSeconds) return null;
  if (typeof iat !== "number") return null;
  if (
    aud !== "authenticated" &&
    !(Array.isArray(aud) && aud.includes("authenticated"))
  ) {
    return null;
  }
  // The signature already proves our own project's Auth made it; the issuer is a second look.
  if (typeof iss !== "string" || !iss.endsWith("/auth/v1")) return null;
  if (role !== "authenticated" || typeof sub !== "string" || sub.length === 0)
    return null;
  return { sub, isAnonymous: payload.is_anonymous !== false };
}

export function jwksFetcher(supabaseUrl: string): FetchKeys {
  return async () => {
    const response = await fetch(
      `${supabaseUrl.replace(/\/$/, "")}/auth/v1/.well-known/jwks.json`,
      {
        signal: AbortSignal.timeout(5000),
      },
    );
    if (!response.ok) throw new Error(`jwks ${response.status}`);
    const body: unknown = await response.json();
    const keys = (body as { keys?: unknown })?.keys;
    return Array.isArray(keys) ? (keys as Jwk[]) : [];
  };
}
