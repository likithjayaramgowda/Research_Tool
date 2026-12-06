import { expect, test, type Page } from "@playwright/test";

import { USER_STATE } from "./support/env";
import { asSession, sessionFromCookies, supabaseUrl } from "./support/supabase";
import { runWorker, testPdf } from "./support/worker";

// Ask → streamed draft → checked answer → chip → Source panel, with a real paper processed by the
// real worker and the API answering from a scripted model (slice 2.3, ADR 0021). No Groq call.

const library = (page: Page) => page.getByRole("complementary", { name: "Library" });
const QUESTION = "How does retrieval augmented generation work?";

test.describe("asking a question of an uploaded paper", { tag: "@ci" }, () => {
  test.use({ storageState: USER_STATE });
  test.setTimeout(180_000);

  for (const [label, viewport] of [
    ["wide", { width: 1280, height: 800 }],
    ["narrow", { width: 390, height: 844 }],
  ] as const) {
    test(`ask, read the checked answer, open the source (${label})`, async ({ page, request }) => {
      // Uploading is done in the wide layout (the library is a drawer on a phone); only asking and
      // reading are tried at the size under test.
      await page.setViewportSize({ width: 1280, height: 800 });
      const name = `ask-${label}-${crypto.randomUUID().slice(0, 8)}.pdf`;
      await page.goto("/app");
      await expect(library(page).getByText("Opening your library")).toHaveCount(0);
      await library(page).locator('input[type="file"]').setInputFiles(testPdf("normal", name));
      await expect(
        library(page).getByTestId("library-paper").filter({ hasText: name }),
      ).toContainText("Uploaded, waiting to be processed");
      const session = await sessionFromCookies(await page.context().cookies());
      const found = await request.get(
        `${supabaseUrl()}/rest/v1/papers?select=id&original_filename=eq.${name}`,
        { headers: asSession(session) },
      );
      const [{ id }] = (await found.json()) as { id: string }[];
      expect((await runWorker(id)).result).toBe("ready");
      // Leave the seed student's library as it was: other suites count what is in it.
      const tidy = async () => {
        await page.setViewportSize({ width: 1280, height: 800 });
        await library(page)
          .getByRole("button", { name: `Delete ${name}` })
          .click();
        await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
        await expect(page.getByRole("dialog")).toHaveCount(0);
      };

      await page.setViewportSize(viewport);
      const box = page.locator("#question");
      await box.fill(QUESTION);
      await page.getByRole("button", { name: "Ask", exact: true }).click();

      const turn = page.getByTestId("turn").first();
      await expect(turn).toHaveAttribute("data-status", "answered", { timeout: 60_000 });
      // The answer is built from the paper's own words, with a chip on each checked claim.
      await expect(turn).toContainText("retrieval augmented");
      const chip = turn.locator("button[data-citation-chip]").first();
      await expect(chip).toBeVisible();
      await expect(page.getByTestId("draft")).toHaveCount(0);
      // Both of the scripted model's sentences (a copied one and a verbatim quote) pass the check.
      await expect(turn.getByTestId("removed-note")).toHaveCount(0);

      await chip.click();
      const source = page
        .getByRole("dialog")
        .or(page.getByRole("complementary", { name: /Source/ }));
      await expect(source.first()).toContainText("retrieval augmented");
      await expect(source.first()).toContainText("page 1");
      await page.keyboard.press("Escape");
      await tidy();
    });
  }

  test("an empty question is not sent", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/app");
    await expect(page.getByRole("button", { name: "Ask", exact: true })).toBeDisabled();
  });
});
