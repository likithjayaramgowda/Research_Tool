import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { USER_STATE } from "./support/env";

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");

async function serious(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  return results.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

// The library with a stored paper and a refused file, and the delete question, in both colour
// modes at both widths: screenshots for the docs, and axe on each. Run one at a time, because
// they share seed user A's library.
test.describe.configure({ mode: "serial" });

for (const theme of THEMES) {
  for (const viewport of VIEWPORTS) {
    test(`library ${theme} ${viewport.name}px`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: viewport.width, height: viewport.height },
        colorScheme: theme,
        reducedMotion: "reduce",
        storageState: USER_STATE,
      });
      const page = await context.newPage();
      await page.goto("/app");
      const narrow = viewport.width < 1024;
      if (narrow) await page.getByRole("button", { name: "Library", exact: true }).click();
      const library = narrow
        ? page.getByRole("dialog", { name: "Library" })
        : page.getByRole("complementary", { name: "Library" });
      await expect(library.getByRole("button", { name: "Choose files" })).toBeEnabled();
      await expect(library.getByText("Opening your library")).toHaveCount(0);

      const name = `A study of sleep ${theme} ${viewport.name}.pdf`;
      await library.locator('input[type="file"]').setInputFiles([
        { name, mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 screenshot") },
        { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("not a pdf") },
      ]);
      const row = library.getByTestId("library-paper").filter({ hasText: name });
      await expect(row).toContainText("Uploaded, waiting to be processed");
      await expect(library.getByText("Only PDF files can be uploaded.")).toBeVisible();
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(SHOTS, `library-${theme}-${viewport.name}.png`) });
      expect(await serious(page)).toEqual([]);

      await library.getByRole("button", { name: `Delete ${name}` }).click();
      const question = page.getByRole("dialog", { name: "Delete this paper?" });
      await expect(question).toBeVisible();
      await page.waitForTimeout(300);
      await page.screenshot({
        path: path.join(SHOTS, `library-delete-${theme}-${viewport.name}.png`),
      });
      expect(await serious(page)).toEqual([]);
      await question.getByRole("button", { name: "Delete", exact: true }).click();
      await expect(question).toHaveCount(0);
      await expect(row).toHaveCount(0);
      await context.close();
    });
  }
}
