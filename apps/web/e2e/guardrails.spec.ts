import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { USER_STATE } from "./support/env";

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");

const refusal = (status: number, code: string) => ({
  status,
  contentType: "application/json",
  body: JSON.stringify({ detail: { code, message: "from the API" } }),
});

// The site-wide refusals (slice 2.7) as a student meets them. The API's answers are faked here:
// what makes the real one say this is proven in supabase/tests/isolation.
test.describe("the guardrails' refusals", { tag: "@ci" }, () => {
  test.use({ storageState: USER_STATE });
  test.describe.configure({ mode: "serial" });

  for (const theme of THEMES) {
    for (const viewport of VIEWPORTS) {
      test(`a full month and a second question, ${theme} ${viewport.name}px`, async ({ page }) => {
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await page.route("**/api/v1/uploads/intent", (route) =>
          route.fulfill(refusal(409, "processing_full")),
        );
        await page.route("**/api/v1/questions", (route) =>
          route.fulfill(refusal(429, "question_in_flight")),
        );
        await page.goto("/app");

        await page.getByRole("textbox", { name: "Ask your papers" }).fill("How is it measured?");
        await page.getByRole("button", { name: "Ask", exact: true }).click();
        await expect(page.getByTestId("turn").first()).toContainText(
          "Your last question is still being answered.",
        );

        const narrow = viewport.width < 1024;
        if (narrow) await page.getByRole("button", { name: "Library", exact: true }).click();
        const library = narrow
          ? page.getByRole("dialog", { name: "Library" })
          : page.getByRole("complementary", { name: "Library" });
        await expect(library.getByText("Opening your library")).toHaveCount(0);
        await library.locator('input[type="file"]').setInputFiles({
          name: "one-too-many.pdf",
          mimeType: "application/pdf",
          buffer: Buffer.from("%PDF-1.4 guardrail"),
        });
        await expect(library).toContainText(
          "Processing is full this month. Uploads open again next month.",
        );
        await page.waitForTimeout(300);
        await page.screenshot({
          path: path.join(SHOTS, `guardrails-${theme}-${viewport.name}.png`),
        });
        const scan = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze();
        expect(scan.violations.map((v) => v.id)).toEqual([]);

        // The student's own limit, next to the upload box and its 30-day note.
        await page.unroute("**/api/v1/uploads/intent");
        await page.route("**/api/v1/uploads/intent", (route) =>
          route.fulfill(refusal(409, "student_limit_reached")),
        );
        await library.locator('input[type="file"]').setInputFiles({
          name: "number-41.pdf",
          mimeType: "application/pdf",
          buffer: Buffer.from("%PDF-1.4 guardrail"),
        });
        await expect(library).toContainText(
          "You have reached this month's limit of 40 processed papers.",
        );
        await library
          .getByText("Accounts inactive for 30 days lose their papers, questions and answers.")
          .scrollIntoViewIfNeeded();
        await page.waitForTimeout(300);
        await page.screenshot({
          path: path.join(SHOTS, `student-limit-${theme}-${viewport.name}.png`),
        });
      });
    }
  }
});
