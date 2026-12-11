import { expect, test, type Page, type Request } from "@playwright/test";

import { NO_SESSION, setting } from "./support/env";
import { supabaseUrl } from "./support/supabase";

/**
 * "Continue with Google", up to the moment the browser leaves for Google.
 *
 * The real Google round trip cannot run in CI (it needs Google's servers, a real account and a
 * person at the consent screen), so these stop at accounts.google.com and check what LitLens
 * asked for on the way: which Auth endpoint, which scopes and which return URL. What happens
 * after Google is covered by the database tests (the upgrade trigger) and by hand.
 */

const BASIC_SCOPES = new Set(["openid", "email", "profile"]);

/** Clicks the button and returns the Auth request that started the flow and Google's URL. */
async function leaveForGoogle(page: Page, authPath: string) {
  // Never actually load Google: answer for it with an empty page.
  await page.route("https://accounts.google.com/**", (route) =>
    route.fulfill({ status: 200, contentType: "text/html", body: "<title>Google</title>" }),
  );
  const authRequest = page.waitForRequest((r: Request) =>
    r.url().startsWith(`${supabaseUrl()}${authPath}`),
  );
  const google = page.waitForRequest((r: Request) =>
    r.url().startsWith("https://accounts.google.com/"),
  );
  const button = page.getByTestId("google-sign-in");
  await expect(button).toBeEnabled();
  await button.click();
  return { auth: await authRequest, google: new URL((await google).url()) };
}

/** Google must ask which account, or signing out of LitLens would sign the visitor straight back in. */
function expectAccountChooser(google: URL) {
  expect(google.searchParams.get("prompt")).toBe("select_account");
}

function expectBasicScopesOnly(google: URL) {
  const scopes = (google.searchParams.get("scope") ?? "").split(" ").filter(Boolean);
  expect(scopes.length).toBeGreaterThan(0);
  for (const scope of scopes) expect(BASIC_SCOPES.has(scope), `scope ${scope}`).toBe(true);
}

test.describe("a visitor without a session", () => {
  test.use({ storageState: NO_SESSION });

  test("signs in with Google, basic scopes, returning to /auth/callback", async ({ page }) => {
    await page.goto("/sign-in?next=%2Fapp");
    await expect(page.getByTestId("google-sign-in")).toHaveAttribute("data-mode", "sign-in");
    const { auth, google } = await leaveForGoogle(page, "/auth/v1/authorize");

    const redirectTo = new URL(auth.url()).searchParams.get("redirect_to");
    expect(redirectTo).toBe(`${setting("NEXT_PUBLIC_SITE_URL")}/auth/callback?next=%2Fapp`);
    // PKCE: the code challenge goes to Auth, and only this browser holds the verifier.
    expect(new URL(auth.url()).searchParams.get("code_challenge")).toBeTruthy();
    expectBasicScopesOnly(google);
    expectAccountChooser(google);
  });
});

test.describe("an anonymous demo session", () => {
  // The project default: the shared anonymous session.

  test("links Google to the same user instead of signing in afresh", async ({ page }) => {
    await page.goto("/sign-in?next=%2Fapp");
    await expect(page.getByTestId("google-sign-in")).toHaveAttribute("data-mode", "link");
    const { auth, google } = await leaveForGoogle(page, "/auth/v1/user/identities/authorize");

    // Linking is an authenticated call: it carries the demo session's own token.
    expect(await auth.headerValue("authorization")).toMatch(/^Bearer /);
    expect(new URL(auth.url()).searchParams.get("redirect_to")).toBe(
      `${setting("NEXT_PUBLIC_SITE_URL")}/auth/callback?next=%2Fapp`,
    );
    expectBasicScopesOnly(google);
    expectAccountChooser(google);
  });

  test("a Google account that already has a library: sign in to it instead", async ({ page }) => {
    // What Auth sends back when the linked Google account belongs to an existing user.
    await page.goto(
      "/auth/callback?error=server_error&error_code=identity_already_exists&next=%2Fdemo",
    );
    await expect(page).toHaveURL(/\/sign-in\?next=%2Fdemo&error=identity_already_exists$/);
    await expect(page.locator("main").getByRole("alert")).toContainText(
      "already has a LitLens library",
    );
    await expect(page.getByTestId("google-sign-in")).toHaveAttribute("data-mode", "sign-in");
  });
});

test.describe("the callback", () => {
  test.use({ storageState: NO_SESSION });

  test("a made-up code is refused and sends the visitor back to sign-in", async ({ page }) => {
    await page.goto("/auth/callback?code=not-a-real-code&next=%2Fapp");
    await expect(page).toHaveURL(/\/sign-in\?next=%2Fapp&error=oauth$/);
    await expect(page.locator("main").getByRole("alert")).toContainText("did not finish");
  });

  test("never redirects off-site, whatever ?next= says", async ({ page }) => {
    await page.goto("/auth/callback?error=x&next=https%3A%2F%2Fevil.example");
    await expect(page).toHaveURL(/^http:\/\/localhost:\d+\/sign-in\?next=%2Fapp&error=oauth$/);
  });
});
