import path from "node:path";

import { defineConfig } from "@playwright/test";

import {
  ANONYMOUS_STATE,
  API_PORT,
  FAIL_PORT,
  PORT,
  TURNSTILE_FAIL_SITE_KEY,
  TURNSTILE_PASS_SITE_KEY,
  setting,
} from "./e2e/support/env";

// The browser tests need a local Supabase (`supabase start`) with the Turnstile always-pass
// TEST secret, because the demo and the library now need a session (slice 0.4), and `uv`,
// because uploads go through the real API (slice 1.1).

const API_URL = `http://127.0.0.1:${API_PORT}`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  workers: 4,
  reporter: [["list"]],
  use: { baseURL: `http://localhost:${PORT}` },
  projects: [
    // Signs in once (anonymous and seed user) and saves the sessions for every test to reuse.
    { name: "setup", testMatch: /sessions\.setup\.ts/ },
    {
      name: "chromium",
      testIgnore: [/.*\.unit\.spec\.ts/, /sessions\.setup\.ts/],
      dependencies: ["setup"],
      // The default visitor is the anonymous demo session; specs that need another one say so.
      use: { storageState: ANONYMOUS_STATE },
    },
  ],
  // Tests run against a production build, which is what visitors get. The same build is
  // started twice: once with Turnstile's always-pass test site key, and once with the
  // always-fail key to prove a visitor who fails the check gets no session. The site key is
  // read at request time, so no second build is needed. Servers start in this order.
  webServer: [
    {
      command: `uv run uvicorn app.main:app --app-dir api --port ${API_PORT}`,
      cwd: path.resolve(__dirname, "../.."),
      url: `${API_URL}/api/v1/health`,
      env: {
        NEXT_PUBLIC_SUPABASE_URL: setting("NEXT_PUBLIC_SUPABASE_URL"),
        NEXT_PUBLIC_SUPABASE_ANON_KEY: setting("NEXT_PUBLIC_SUPABASE_ANON_KEY"),
        // A scripted model that echoes the first source (api/app/llm.py). It switches itself off
        // unless the database is on this machine, and no browser test calls Groq (ADR 0021).
        LITLENS_FAKE_LLM: "1",
        // The test paper is made-up filler, so no question is "close" to it: let anything through.
        LITLENS_MIN_SIMILARITY: "0",
      },
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: `pnpm build && pnpm exec next start -p ${PORT}`,
      url: `http://localhost:${PORT}`,
      env: { TURNSTILE_SITE_KEY: TURNSTILE_PASS_SITE_KEY, LOCAL_API_URL: API_URL },
      reuseExistingServer: !process.env.CI,
      timeout: 240_000,
    },
    {
      command: `pnpm exec next start -p ${FAIL_PORT}`,
      url: `http://localhost:${FAIL_PORT}`,
      env: { TURNSTILE_SITE_KEY: TURNSTILE_FAIL_SITE_KEY },
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
