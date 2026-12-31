import { expect, test } from "@playwright/test";

import { NO_SESSION } from "./support/env";

// Tagged @ci: Google requires the home page to link the privacy policy, so a footer that loses
// the link must fail the build.
test.describe("the privacy policy", { tag: "@ci" }, () => {
  test.use({ storageState: NO_SESSION });

  test("/privacy loads and says what it must", async ({ page }) => {
    const response = await page.goto("/privacy");
    expect(response?.status()).toBe(200);
    await expect(page.getByRole("heading", { level: 1, name: "Privacy policy" })).toBeVisible();
    const text = (await page.locator("main").innerText()).replace(/\s+/g, " ");
    // The facts the policy has to state (D5, D6, D8, D9, D23), so editing one away is noticed.
    for (const phrase of [
      "your name and email address",
      "private to your account",
      "30 days without activity",
      "along with your saved questions and answers",
      "not been used for 7 days is deleted",
      "not stored",
      "Groq",
      "Cloudflare Turnstile",
      "OpenAlex",
      "title and abstract",
      "does not log what you type",
      "not the text of your papers",
      "Download my data",
      "Delete my account",
      "within the last 15 minutes",
      "monthly processing allowance",
    ]) {
      expect(text, `the policy no longer says "${phrase}"`).toContain(phrase);
    }
    expect(text).not.toContain("Semantic Scholar"); // no longer used
    // Placeholder wording is wrapped in draft(), so no marker may show (D29).
    expect(text).not.toContain("TODO(copy)");
    await expect(page.getByTestId("privacy-contact").getByRole("link").first()).toBeVisible();
  });

  test("the home page footer links to it, and the link works", async ({ page }) => {
    await page.goto("/");
    const link = page.getByRole("contentinfo").getByRole("link", { name: "Privacy policy" });
    await expect(link).toHaveAttribute("href", "/privacy");
    await link.click();
    await expect(page).toHaveURL(/\/privacy$/);
    await expect(page.getByRole("heading", { level: 1, name: "Privacy policy" })).toBeVisible();
  });

  for (const path of ["/sign-in", "/privacy"]) {
    test(`the footer on ${path} links to it too`, async ({ page }) => {
      await page.goto(path);
      const link = page.getByRole("contentinfo").getByRole("link", { name: "Privacy policy" });
      await expect(link).toHaveAttribute("href", "/privacy");
    });
  }

  test("there is always a way to make contact", async ({ page }) => {
    await page.goto("/privacy");
    const contact = page.getByTestId("privacy-contact");
    await expect(
      contact.getByRole("link", { name: /GitHub/ }),
      "the GitHub issues link is the fallback when no support email is set",
    ).toHaveAttribute("href", /github\.com\/likithjayaramgowda\/Research_Tool\/issues$/);
    // If a support email is set it must be a real mailto link.
    for (const mailto of await contact.locator('a[href^="mailto:"]').all()) {
      await expect(mailto).toHaveAttribute("href", /^mailto:[^\s@]+@[^\s@]+\.[^\s@]+$/);
    }
  });
});
