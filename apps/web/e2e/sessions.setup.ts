import { expect, test as setup } from "@playwright/test";

import { ANONYMOUS_STATE, PORT, USER_STATE } from "./support/env";
import { seedUserCookies } from "./support/supabase";

/**
 * Runs once before the browser tests and saves two sessions for them to reuse.
 *
 * Supabase allows about 30 anonymous sign-ins per hour per IP, and local Auth 30 password
 * sign-ins per 5 minutes. A suite that made a session per test would start failing for reasons
 * that have nothing to do with the code, so every test borrows one of these instead.
 */

setup("an anonymous visitor passes Turnstile and reaches the demo", async ({ page }) => {
  // This is also the end-to-end check of D8's happy path, through the real sign-in page, the
  // real Turnstile widget (with the always-pass test key) and real Supabase Auth.
  await page.goto("/demo");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fdemo$/);
  const enter = page.getByTestId("demo-sign-in");
  await expect(enter).toBeEnabled({ timeout: 30_000 }); // Turnstile has produced a token
  await enter.click();
  await page.waitForURL("**/demo");
  await expect(page.getByRole("complementary", { name: "Library" })).toBeVisible();
  await page.context().storageState({ path: ANONYMOUS_STATE });
});

setup("a signed-in user (seed user A standing in for Google)", async ({ page }) => {
  const cookies = await seedUserCookies();
  await page
    .context()
    .addCookies(
      cookies.map((cookie) => ({ ...cookie, domain: "localhost", path: "/", sameSite: "Lax" })),
    );
  await page.goto(`http://localhost:${PORT}/app`);
  await expect(page).toHaveURL(/\/app$/);
  await page.context().storageState({ path: USER_STATE });
});
