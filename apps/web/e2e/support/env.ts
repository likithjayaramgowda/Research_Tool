import { readFileSync } from "node:fs";
import path from "node:path";

/**
 * Settings for the browser tests: from the environment (CI), else from apps/web/.env.local
 * (a developer's machine). Playwright does not load .env files itself, and this avoids adding a
 * dotenv dependency for six lines of parsing.
 */
function fromEnvLocal(): Record<string, string> {
  try {
    const text = readFileSync(path.resolve(__dirname, "../../.env.local"), "utf8");
    const out: Record<string, string> = {};
    for (const line of text.split("\n")) {
      const match = /^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/.exec(line);
      if (match) out[match[1]] = match[2];
    }
    return out;
  } catch {
    return {};
  }
}

const local = fromEnvLocal();

export function setting(name: string): string {
  const value = process.env[name] || local[name];
  if (!value) throw new Error(`${name} is not set (environment or apps/web/.env.local).`);
  return value;
}

// Cloudflare's published Turnstile TEST keys. Never real credentials.
export const TURNSTILE_PASS_SITE_KEY = "1x00000000000000000000AA";
export const TURNSTILE_FAIL_SITE_KEY = "2x00000000000000000000AB";
/** The token the test site keys produce; Auth accepts it only with the always-pass secret. */
export const TURNSTILE_TEST_TOKEN = "XXXX.DUMMY.TOKEN.XXXX";

export const PORT = 3100;
/** The same build, started with the always-fail site key. */
export const FAIL_PORT = 3101;

/** The real API, started for the tests; the web build proxies /api to it (next.config.ts). */
export const API_PORT = 8100;

export const STATE_DIR = path.resolve(__dirname, "../.auth");
export const ANONYMOUS_STATE = path.join(STATE_DIR, "anonymous.json");
export const USER_STATE = path.join(STATE_DIR, "user.json");
export const NO_SESSION = { cookies: [], origins: [] };

/** Seed user A (supabase/seed.sql): local and CI only. Stands in for a Google user. */
export const SEED_USER = { email: "user-a@litlens.test", password: "local-test-password" };
