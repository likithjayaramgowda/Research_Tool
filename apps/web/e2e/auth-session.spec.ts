import { expect, test, type Page } from "@playwright/test";

import { ANONYMOUS_STATE, NO_SESSION, USER_STATE } from "./support/env";
import {
  anonKey,
  asSession,
  seedUserCookies,
  sessionFromCookies,
  supabaseUrl,
} from "./support/supabase";

const DEMO_COLLECTION = "00000000-0000-0000-0000-0000000000de";

/** Counts this page's calls to record_usage. */
function countPings(page: Page) {
  const pings: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/rest/v1/rpc/record_usage")) pings.push(request.postData() ?? "");
  });
  return pings;
}

test.describe("route protection", () => {
  test.describe("with no session", () => {
    test.use({ storageState: NO_SESSION });
    for (const path of ["/app", "/demo"]) {
      test(`${path} sends the visitor to sign-in, remembering where they were going`, async ({
        page,
      }) => {
        await page.goto(path);
        await expect(page).toHaveURL(new RegExp(`/sign-in\\?next=%2F${path.slice(1)}$`));
        await expect(page.getByRole("heading", { name: "Sign in", level: 1 })).toBeVisible();
      });
    }
  });

  test("an anonymous demo session may read the demo but not open a library", async ({ page }) => {
    await page.goto("/demo");
    await expect(page).toHaveURL(/\/demo$/);
    await page.goto("/app");
    await expect(page).toHaveURL(/\/sign-in\?next=%2Fapp$/);
  });

  test.describe("a signed-in user", () => {
    test.use({ storageState: USER_STATE });
    test("opens the library, and skips the sign-in page", async ({ page }) => {
      await page.goto("/app");
      await expect(page).toHaveURL(/\/app$/);
      await page.goto("/sign-in");
      await expect(page).toHaveURL(/\/app$/);
    });
  });
});

test.describe("the activity ping (D25)", () => {
  test("fires once per session, not on every navigation", async ({ page }) => {
    const pings = countPings(page);
    await page.goto("/demo");
    await expect(page.getByTestId("allowance")).toHaveText(/questions? left today$/);
    expect(pings).toEqual(['{"kind":"activity"}']);

    // A client-side navigation away and back, a reload, and a fresh visit in the same tab.
    await page.getByRole("link", { name: "LitLens" }).click();
    await expect(page).toHaveURL(/\/$/);
    await page.locator("main a[href='/demo']").first().click();
    await expect(page).toHaveURL(/\/demo$/);
    await expect(page.getByTestId("allowance")).toBeVisible();
    await page.reload();
    await expect(page.getByTestId("allowance")).toBeVisible();
    await page.goto("/demo");
    await expect(page.getByTestId("allowance")).toBeVisible();

    expect(pings).toHaveLength(1);
  });
});

test.describe("an anonymous session without a profile row (D21)", () => {
  test("can do everything the demo needs", async ({ page, request, context }) => {
    const session = await sessionFromCookies(await context.cookies());
    expect(session.user.is_anonymous).toBe(true);
    const headers = asSession(session);

    // It really has no profile...
    const profiles = await request.get(
      `${supabaseUrl()}/rest/v1/profiles?select=id&id=eq.${session.user.id}`,
      { headers },
    );
    expect(profiles.status()).toBe(200);
    expect(await profiles.json()).toEqual([]);

    // ...and still reads the demo library and gets its allowance.
    const demo = await request.get(
      `${supabaseUrl()}/rest/v1/collections?select=id&id=eq.${DEMO_COLLECTION}`,
      { headers },
    );
    expect(await demo.json()).toEqual([{ id: DEMO_COLLECTION }]);
    const ping = await request.post(`${supabaseUrl()}/rest/v1/rpc/record_usage`, {
      headers,
      data: { kind: "activity" },
    });
    expect(ping.status()).toBe(200);
    expect((await ping.json()).questions.allowance).toBe(3);

    // The lens works for this session (on the sample desk, which has a fixed answer).
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/design/desk");
    await expect(page.getByRole("complementary", { name: "Library" })).toBeVisible();
    await page
      .locator("#conversation")
      .getByRole("button", { name: "Source: Hartigan et al., 2022, p. 3" })
      .click();
    await expect(
      page.getByRole("region", { name: "Source passages" }).locator('[data-passage-id="s3"]'),
    ).toHaveAttribute("data-lens-state", "focused");
    // The demo page: the whole desk renders and the session is labelled.
    await page.goto("/demo");
    await expect(page.getByRole("complementary", { name: "Library" })).toBeVisible();
    // D38: no source drawer until something is chosen.
    await expect(page.getByRole("complementary", { name: "Source" })).toHaveCount(0);
    await expect(page.getByTestId("account-menu")).toHaveText("Demo session");
    await expect(page.getByTestId("allowance")).toHaveText(/left today$/);
  });

  test("sees the upload area, switched off, with the reason and the way in", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/demo");
    const library = page.getByRole("complementary", { name: "Library" });
    await expect(library.getByText("Drop PDF files here")).toBeVisible();
    await expect(library.getByTestId("upload-gate")).toContainText("needs a Google account");
    await expect(library.getByRole("button", { name: "Choose files" })).toHaveCount(0);
    await library.getByRole("link", { name: "Sign in with Google" }).click();
    await expect(page).toHaveURL(/\/sign-in\?next=%2Fapp$/);
    await expect(page.getByTestId("google-sign-in")).toHaveAttribute("data-mode", "link");
  });
});

test.describe("a signed-in user's library", () => {
  test.use({ storageState: USER_STATE, viewport: { width: 1280, height: 800 } });

  test("can upload, and is named in the account menu", async ({ page }) => {
    await page.goto("/app");
    const library = page.getByRole("complementary", { name: "Library" });
    await expect(library.getByRole("button", { name: "Choose files" })).toBeEnabled();
    await expect(library.getByTestId("upload-gate")).toHaveCount(0);
    await expect(page.getByTestId("account-menu")).toHaveText("Test User A");
    await expect(page.getByTestId("allowance")).toHaveText(/left today$/);
  });
});

test.describe("sign-out", () => {
  // Its own session: signing out ends it, which would break every test sharing it.
  test.use({ storageState: NO_SESSION, viewport: { width: 1280, height: 800 } });

  test("clears the session in the browser and on the server", async ({
    page,
    context,
    request,
  }) => {
    const cookies = await seedUserCookies();
    await context.addCookies(
      cookies.map((cookie) => ({ ...cookie, domain: "localhost", path: "/", sameSite: "Lax" })),
    );
    const { refresh_token } = await sessionFromCookies(cookies);

    await page.goto("/app");
    // The page briefly holds a second, server-rendered account button while it settles (see
    // account.spec.ts): wait until one is left, then click the first, which is the one that stays.
    await expect(page.getByTestId("account-menu")).toHaveCount(1);
    await page.getByTestId("account-menu").first().click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/$/);

    // Browser: the session cookies are gone, and the library is closed again.
    const left = (await context.cookies()).filter((c) => c.name.includes("auth-token"));
    expect(left).toEqual([]);
    await page.goto("/app");
    await expect(page).toHaveURL(/\/sign-in\?next=%2Fapp$/);

    // Server: Auth revoked the session, so its refresh token no longer works anywhere.
    const refresh = await request.post(`${supabaseUrl()}/auth/v1/token?grant_type=refresh_token`, {
      headers: { apikey: anonKey() },
      data: { refresh_token },
    });
    expect(refresh.status()).toBe(400);
  });
});

test("the saved sessions are what the tests assume", async () => {
  // Guards against a setup change that quietly swaps the two.
  const { readFile } = await import("node:fs/promises");
  const anonymous = JSON.parse(await readFile(ANONYMOUS_STATE, "utf8"));
  const user = JSON.parse(await readFile(USER_STATE, "utf8"));
  expect((await sessionFromCookies(anonymous.cookies)).user.is_anonymous).toBe(true);
  expect((await sessionFromCookies(user.cookies)).user.is_anonymous).toBe(false);
});
