import { expect, test } from "@playwright/test";

import { type Jwk, KeyCache, verifyUserToken } from "../../../supabase/functions/embed/user_token";

// The embed function's own check of a user's token (ADR 0019). Real ES256 keys and signatures,
// made here with Web Crypto: nothing is mocked except the network fetch of the key list.

const NOW = 1_800_000_000;

function b64url(data: Uint8Array | string): string {
  const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
  return Buffer.from(bytes).toString("base64url");
}

async function makeKey(kid: string) {
  const pair = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, [
    "sign",
    "verify",
  ]);
  const jwk = (await crypto.subtle.exportKey("jwk", pair.publicKey)) as Jwk;
  return { kid, privateKey: pair.privateKey, jwk: { ...jwk, kid, alg: "ES256" } as Jwk };
}

type Signer = Awaited<ReturnType<typeof makeKey>>;

async function sign(
  signer: Signer,
  claims: Record<string, unknown> = {},
  header: Record<string, unknown> = {},
): Promise<string> {
  const head = b64url(JSON.stringify({ alg: "ES256", typ: "JWT", kid: signer.kid, ...header }));
  const body = b64url(
    JSON.stringify({
      iss: "https://x.supabase.co/auth/v1",
      aud: "authenticated",
      sub: "user-1",
      role: "authenticated",
      is_anonymous: false,
      iat: NOW - 10,
      exp: NOW + 3600,
      ...claims,
    }),
  );
  const signature = await crypto.subtle.sign(
    { name: "ECDSA", hash: "SHA-256" },
    signer.privateKey,
    new TextEncoder().encode(`${head}.${body}`),
  );
  return `${head}.${body}.${b64url(new Uint8Array(signature))}`;
}

function cacheOf(...signers: Signer[]) {
  const listed = signers.map((s) => s.jwk);
  let clock = 0;
  const cache = new KeyCache(
    async () => listed,
    () => clock,
  );
  return {
    cache,
    listed,
    advance: (ms: number) => void (clock += ms),
  };
}

test("a valid token gives the user and the anonymous flag", async () => {
  const key = await makeKey("k1");
  const { cache } = cacheOf(key);
  expect(await verifyUserToken(await sign(key), cache, NOW)).toEqual({
    sub: "user-1",
    isAnonymous: false,
  });
  expect(await verifyUserToken(await sign(key, { is_anonymous: true }), cache, NOW)).toEqual({
    sub: "user-1",
    isAnonymous: true,
  });
});

test("an expired token, the wrong audience, role or issuer are refused", async () => {
  const key = await makeKey("k1");
  const { cache } = cacheOf(key);
  for (const bad of [
    { exp: NOW - 3600 },
    { aud: "other" },
    { role: "anon" },
    { role: "service_role" },
    { iss: "https://x.supabase.co/somewhere-else" },
    { sub: "" },
    { iat: undefined },
  ]) {
    expect(await verifyUserToken(await sign(key, bad), cache, NOW), JSON.stringify(bad)).toBeNull();
  }
});

test("a token just past its expiry is inside the clock leeway, one far past is not", async () => {
  const key = await makeKey("k1");
  const { cache } = cacheOf(key);
  expect(await verifyUserToken(await sign(key, { exp: NOW - 2 }), cache, NOW)).not.toBeNull();
  expect(await verifyUserToken(await sign(key, { exp: NOW - 60 }), cache, NOW)).toBeNull();
});

test("a tampered payload or a signature from another key is refused", async () => {
  const key = await makeKey("k1");
  const impostor = await makeKey("k1"); // same key id, different key
  const { cache } = cacheOf(key);
  const [head, , sig] = (await sign(key)).split(".");
  const forged = b64url(
    JSON.stringify({
      sub: "someone-else",
      aud: "authenticated",
      role: "authenticated",
      iss: "https://x/auth/v1",
      iat: NOW,
      exp: NOW + 99,
    }),
  );
  expect(await verifyUserToken(`${head}.${forged}.${sig}`, cache, NOW)).toBeNull();
  expect(await verifyUserToken(await sign(impostor), cache, NOW)).toBeNull();
});

test("alg none, a made-up algorithm and garbage are refused; HS256 is left to Auth", async () => {
  const key = await makeKey("k1");
  const { cache } = cacheOf(key);
  const payload = b64url(JSON.stringify({ sub: "u", exp: NOW + 99 }));
  expect(
    await verifyUserToken(
      `${b64url(JSON.stringify({ alg: "none", kid: "k1" }))}.${payload}.`,
      cache,
      NOW,
    ),
  ).toBeNull();
  expect(
    await verifyUserToken(
      `${b64url(JSON.stringify({ alg: "RS256", kid: "k1" }))}.${payload}.AAAA`,
      cache,
      NOW,
    ),
  ).toBeNull();
  expect(
    await verifyUserToken(
      `${b64url(JSON.stringify({ alg: "ES256" }))}.${payload}.AAAA`,
      cache,
      NOW,
    ),
  ).toBeNull();
  for (const garbage of ["", "a.b", "a.b.c", "x".repeat(40), "...."]) {
    expect(await verifyUserToken(garbage, cache, NOW)).toBeNull();
  }
  expect(
    await verifyUserToken(
      `${b64url(JSON.stringify({ alg: "HS256", typ: "JWT" }))}.${payload}.AAAA`,
      cache,
      NOW,
    ),
  ).toBe("legacy");
});

test("keys are fetched once and reused; an unknown key id costs at most one fetch per 30 s", async () => {
  const key = await makeKey("k1");
  const stranger = await makeKey("forged");
  const { cache, advance } = cacheOf(key);
  await verifyUserToken(await sign(key), cache, NOW);
  await verifyUserToken(await sign(key), cache, NOW);
  expect(cache.fetches).toBe(1);
  for (let i = 0; i < 20; i++) {
    expect(await verifyUserToken(await sign(stranger), cache, NOW)).toBeNull();
    advance(100);
  }
  expect(cache.fetches).toBe(1);
  advance(31_000);
  await verifyUserToken(await sign(stranger), cache, NOW);
  expect(cache.fetches).toBe(2);
});

test("a rotation is picked up, and keys already held survive Supabase being unreachable", async () => {
  const oldKey = await makeKey("old");
  const newKey = await makeKey("new");
  const listed: Jwk[] = [oldKey.jwk];
  let clock = 0;
  let down = false;
  const cache = new KeyCache(
    async () => {
      if (down) throw new Error("down");
      return [...listed];
    },
    () => clock,
  );
  expect(await verifyUserToken(await sign(oldKey), cache, NOW)).not.toBeNull();
  listed.push(newKey.jwk);
  clock += 31_000;
  expect(await verifyUserToken(await sign(newKey), cache, NOW)).not.toBeNull();
  down = true;
  clock += 11 * 60_000;
  expect(await verifyUserToken(await sign(oldKey), cache, NOW)).not.toBeNull();
});

test("with no keys and no network the check throws rather than letting anyone in", async () => {
  const key = await makeKey("k1");
  const cache = new KeyCache(async () => {
    throw new Error("down");
  });
  await expect(verifyUserToken(await sign(key), cache, NOW)).rejects.toThrow();
});
