import { defineConfig } from "@playwright/test";

import {
  ANONYMOUS_STATE,
  FAIL_PORT,
  PORT,
  TURNSTILE_FAIL_SITE_KEY,
  TURNSTILE_PASS_SITE_KEY,
} from "./e2e/support/env";

// The browser tests need a local Supabase (`supabase start`) with the Turnstile always-pass
// TEST secret, because the demo and the library now need a session (slice 0.4).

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
      command: `pnpm build && pnpm exec next start -p ${PORT}`,
      url: `http://localhost:${PORT}`,
      env: { TURNSTILE_SITE_KEY: TURNSTILE_PASS_SITE_KEY },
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
