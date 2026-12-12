import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";

import { createServerClient } from "@supabase/ssr";
import type { Session } from "@supabase/supabase-js";

import { SEED_USER, TURNSTILE_TEST_TOKEN, setting } from "./env";

export interface StateCookie {
  name: string;
  value: string;
}

export const supabaseUrl = () => setting("NEXT_PUBLIC_SUPABASE_URL");
export const anonKey = () => setting("NEXT_PUBLIC_SUPABASE_ANON_KEY");

/**
 * Session cookies for seed user A, written by @supabase/ssr itself so the format (name, base64
 * encoding, chunking) is exactly what the app reads.
 *
 * Why not Google: the real Google flow cannot run in CI. A password sign-in gives the same kind
 * of session (a non-anonymous user with a profile), which is what the app checks.
 */
export async function seedUserCookies(): Promise<StateCookie[]> {
  const jar: StateCookie[] = [];
  const client = createServerClient(supabaseUrl(), anonKey(), {
    cookies: {
      getAll: () => [],
      setAll: (cookies) => {
        for (const { name, value } of cookies) jar.push({ name, value });
      },
    },
  });
  const { error } = await client.auth.signInWithPassword({
    ...SEED_USER,
    options: { captchaToken: TURNSTILE_TEST_TOKEN },
  });
  if (error) throw new Error(`seed user sign-in failed: ${error.message}`);
  return jar.filter((cookie) => cookie.value !== "");
}

/** Session cookies for a student made just now, for tests that change what a student owns. */
export async function newUserCookies(): Promise<StateCookie[]> {
  const jar: StateCookie[] = [];
  const client = createServerClient(supabaseUrl(), anonKey(), {
    cookies: {
      getAll: () => [],
      setAll: (cookies) => {
        for (const { name, value } of cookies) jar.push({ name, value });
      },
    },
  });
  const { data, error } = await client.auth.signUp({
    email: `e2e-${randomUUID()}@litlens.test`,
    password: SEED_USER.password,
    options: { captchaToken: TURNSTILE_TEST_TOKEN },
  });
  if (error || !data.session) throw new Error(`sign-up failed: ${error?.message}`);
  return jar.filter((cookie) => cookie.value !== "");
}

/**
 * A student whose sign-in is 16 minutes old: the local database is told so, then the token is
 * refreshed, as it would be for a browser left open.
 */
export async function staleUserCookies(): Promise<StateCookie[]> {
  const cookies = await newUserCookies();
  const { access_token, refresh_token } = await sessionFromCookies(cookies);
  const claims = JSON.parse(Buffer.from(access_token.split(".")[1], "base64url").toString()) as {
    session_id: string;
  };
  execFileSync("docker", [
    ..."exec supabase_db_litlens psql -U postgres -d postgres -v ON_ERROR_STOP=1 -c".split(" "),
    "update auth.mfa_amr_claims set created_at = now() - interval '16 minutes', " +
      `updated_at = now() - interval '16 minutes' where session_id = '${claims.session_id}'`,
  ]);
  const jar: StateCookie[] = [];
  const client = createServerClient(supabaseUrl(), anonKey(), {
    cookies: {
      getAll: () => cookies,
      setAll: (set) => {
        for (const { name, value } of set) jar.push({ name, value });
      },
    },
  });
  const { error } = await client.auth.refreshSession({ refresh_token });
  if (error) throw new Error(`refresh failed: ${error.message}`);
  return jar.filter((cookie) => cookie.value !== "");
}

/** The session held in a set of cookies (from a saved storage state), read by @supabase/ssr. */
export async function sessionFromCookies(cookies: StateCookie[]): Promise<Session> {
  const client = createServerClient(supabaseUrl(), anonKey(), {
    cookies: { getAll: () => cookies, setAll: () => {} },
  });
  const { data, error } = await client.auth.getSession();
  if (error || !data.session) throw new Error("no session in these cookies");
  return data.session;
}

/** A PostgREST request as that session: the public anon key plus the session's own JWT. */
export function asSession(session: Session) {
  return {
    apikey: anonKey(),
    Authorization: `Bearer ${session.access_token}`,
    "Content-Type": "application/json",
  };
}
