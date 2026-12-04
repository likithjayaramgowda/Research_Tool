import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { USER_STATE } from "./support/env";
import { runWorker, testPdf } from "./support/worker";
import { asSession, sessionFromCookies, supabaseUrl } from "./support/supabase";

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");

async function serious(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  return results.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

// The library with a ready paper, a failed one and one being processed, in both colour modes at
// both widths: screenshots for the docs, and axe on each. One at a time: the user is shared.
test.describe.configure({ mode: "serial" });

for (const theme of THEMES) {
  for (const viewport of VIEWPORTS) {
    test(`processing ${theme} ${viewport.name}px`, async ({ browser, request }) => {
      test.setTimeout(180_000);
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
      await expect(library.getByText("Opening your library")).toHaveCount(0);
      const session = await sessionFromCookies(await context.cookies());
      const tag = `${theme} ${viewport.name}`;
      const row = (name: string) => library.getByTestId("library-paper").filter({ hasText: name });

      const add = async (kind: "normal" | "scanned", name: string) => {
        await library.locator('input[type="file"]').setInputFiles(testPdf(kind, name));
        await expect(row(name)).toContainText("Uploaded, waiting to be processed");
        const response = await request.get(
          `${supabaseUrl()}/rest/v1/papers?select=id&original_filename=eq.${encodeURIComponent(name)}`,
          { headers: asSession(session) },
        );
        return ((await response.json()) as { id: string }[])[0].id;
      };

      const names = [
        `Finished study ${tag}.pdf`,
        `Scanned copy ${tag}.pdf`,
        `New study ${tag}.pdf`,
      ];
      const finished = await add("normal", names[0]);
      expect((await runWorker(finished)).result).toBe("ready");
      const scanned = await add("scanned", names[1]);
      expect((await runWorker(scanned)).result).toBe("failed");
      const slow = await add("normal", names[2]);
      const worker = runWorker(slow, 4);
      await expect(row(names[2])).toContainText("Splitting into passages", { timeout: 90_000 });
      await expect(row(names[0])).toContainText("Ready");
      await page.screenshot({
        path: path.join(SHOTS, `library-processing-${theme}-${viewport.name}.png`),
      });
      expect(await serious(page)).toEqual([]);
      const sideways = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      );
      expect(sideways).toBe(false);
      await worker;

      for (const name of names) {
        await library.getByRole("button", { name: `Delete ${name}` }).click();
        const question = page.getByRole("dialog", { name: "Delete this paper?" });
        await question.getByRole("button", { name: "Delete", exact: true }).click();
        await expect(question).toHaveCount(0);
        await expect(row(name)).toHaveCount(0);
      }
      await context.close();
    });
  }
}
