import { expect, test } from "@playwright/test";

import { FAIL_PORT, NO_SESSION } from "./support/env";
import { anonKey, supabaseUrl } from "./support/supabase";

// D8: Turnstile guards anonymous sessions. The happy path (pass the check, reach the demo) runs
// in sessions.setup.ts; these are the ways in that must stay shut.
test.use({ storageState: NO_SESSION });

test("a visitor who fails Turnstile sees why and gets no session", async ({ page, context }) => {
  // The second server runs the same build with Cloudflare's always-fail test site key.
  await page.goto(`http://localhost:${FAIL_PORT}/sign-in?next=%2Fdemo`);
  await expect(page.getByTestId("demo-error")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("demo-sign-in")).toBeDisabled();

  const cookies = await context.cookies();
  expect(cookies.filter((c) => c.name.startsWith("sb-"))).toEqual([]);
  await page.goto(`http://localhost:${FAIL_PORT}/demo`);
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fdemo$/);
});

test("Auth refuses an anonymous sign-in that skips Turnstile", async ({ request }) => {
  // Going around the page entirely: straight to Supabase Auth with the public anon key.
  const response = await request.post(`${supabaseUrl()}/auth/v1/signup`, {
    headers: { apikey: anonKey() },
    data: {},
  });
  expect(response.status()).toBe(400);
  expect((await response.json()).error_code).toBe("captcha_failed");
});

test("the demo button waits for Turnstile", async ({ page }) => {
  // Hold back Cloudflare's script, so the check can never finish.
  await page.route("https://challenges.cloudflare.com/**", (route) => route.abort());
  await page.goto("/sign-in?next=%2Fdemo");
  await expect(page.getByRole("heading", { name: "The demo" })).toBeVisible();
  await expect(page.getByTestId("demo-sign-in")).toBeDisabled();
});
