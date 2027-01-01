import { expect, test, type Page } from "@playwright/test";

import { USER_STATE } from "./support/env";

const passage = (page: Page, id: string) =>
  page.getByRole("region", { name: "Source passages" }).locator(`[data-passage-id="${id}"]`);
const chip = (page: Page, label: string) =>
  page.locator("#conversation").locator("button[data-citation-chip]", { hasText: label });

// The sample desk as an anonymous demo session (the project default); the library as a signed-in
// user. The real /demo is tried in demo.spec.ts.
for (const route of ["/design/desk", "/app"]) {
  test.describe(`${route} on a wide screen`, () => {
    test.use({ viewport: { width: 1280, height: 800 } });
    if (route === "/app") test.use({ storageState: USER_STATE });

    test("shows library and conversation, the source closed, and what is sample", async ({
      page,
    }) => {
      await page.goto(route);
      await expect(page.getByRole("complementary", { name: "Library" })).toBeVisible();
      await expect(page.locator("#conversation")).toBeVisible();
      // D38: the source drawer is closed until something is chosen.
      await expect(page.getByRole("complementary", { name: "Source" })).toHaveCount(0);
      // The sample desk says so; a student's own is not, and says nothing of the kind.
      if (route === "/design/desk") await expect(page.getByText("Sample library")).toBeVisible();
      else await expect(page.getByText("Sample library")).toHaveCount(0);
      // Gaps are sample data until slice 3.4, so only the sample desk has a tab for them. A
      // student's own desk also has Paper cards (slice 3.1), since they can make them.
      if (route === "/design/desk") {
        await expect(page.getByRole("tab", { name: "Answers" })).toBeVisible();
        await expect(page.getByRole("tab", { name: "Paper cards" })).toBeVisible();
        await expect(page.getByRole("tab", { name: "Gaps", exact: true })).toBeVisible();
      } else {
        await expect(page.locator("#question")).toBeVisible();
        await expect(page.getByRole("tab", { name: "Gaps", exact: true })).toHaveCount(0);
      }
    });

    // @ci: the workspace lens runs in the CI e2e job (pnpm test:e2e:ci).
    test("the lens works here: chip, Enter, Escape", { tag: "@ci" }, async ({ page }) => {
      // /app has no sample answer any more: its real chips are tried in ask.spec.ts.
      test.skip(route === "/app", "the sample answer lives on /design/desk");
      await page.goto(route);
      // The chip is on screen before React has hydrated it, and a key pressed in that gap does
      // nothing. Retry until the page reacts rather than guessing how long hydration takes.
      await expect(async () => {
        await chip(page, "Hartigan et al., 2022, p. 3").focus();
        await page.keyboard.press("Enter");
        await expect(passage(page, "s3")).toHaveAttribute("data-lens-state", "focused", {
          timeout: 500,
        });
      }).toPass();
      await expect(passage(page, "s1")).toHaveAttribute("data-lens-state", "dimmed");
      await page.keyboard.press("Escape");
      await expect(page.getByRole("complementary", { name: "Source" })).toHaveCount(0);
      await expect(chip(page, "Hartigan et al., 2022, p. 3")).toBeFocused();
    });

    test("tabs switch between answers, paper cards and gaps", async ({ page }) => {
      test.skip(route === "/app", "no tabs until paper cards and gaps are real");
      await page.goto(route);
      await page.getByRole("tab", { name: "Paper cards" }).click();
      await expect(
        page.getByText("Does an irregular sleep schedule affect attention"),
      ).toBeVisible();
      await page.getByRole("tab", { name: "Gaps", exact: true }).click();
      await expect(page.getByRole("heading", { name: "Gap Check" })).toBeVisible();
    });
  });
}

test.describe("/design/desk on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the library is a drawer", async ({ page }) => {
    await page.goto("/design/desk");
    await expect(page.getByRole("complementary", { name: "Library" })).toBeHidden();
    await page.getByRole("button", { name: "Library", exact: true }).click();
    const drawer = page.getByRole("dialog", { name: "Library" });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText("Drop PDF files here")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
  });

  test("choosing a chip opens the source as a bottom sheet with the passage in focus", async ({
    page,
  }) => {
    await page.goto("/design/desk");
    await chip(page, "Calloway et al., 2023, p. 11").click();
    const sheet = page.getByRole("dialog", { name: "Source" });
    await expect(sheet).toBeVisible();
    await expect(passage(page, "s4")).toHaveAttribute("data-lens-state", "focused");
    await expect(passage(page, "s1")).toHaveAttribute("data-lens-state", "dimmed");
  });

  test("the source covers the screen and closes by button, back to the chip", async ({ page }) => {
    await page.goto("/design/desk");
    const opener = chip(page, "Calloway et al., 2023, p. 11");
    await opener.click();
    const sheet = page.getByRole("dialog", { name: "Source" });
    await expect.poll(async () => (await sheet.boundingBox())?.height).toBe(844);
    await sheet.getByRole("button", { name: "Close source" }).click();
    await expect(sheet).toHaveCount(0);
    await expect(opener).toBeFocused();
  });

  test("nothing scrolls sideways", async ({ page }) => {
    await page.goto("/design/desk");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
