import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { oneQuestionAtATime } from "./support/one-question";
import { finalOnly, NO_AUTHOR_ANSWER, NOT_FOUND } from "./support/answers";
import { USER_STATE } from "./support/env";
import { asSession, sessionFromCookies, supabaseUrl } from "./support/supabase";
import { runWorker, testPdf } from "./support/worker";

// A real answer (scripted model, real worker, real search) with its chip and the Source panel
// open, in both colour modes at both widths: screenshots for the docs, and axe on each.
// Serial: they share seed user A's library and daily question allowance.
const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");

async function serious(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  return results.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

test.describe.configure({ mode: "serial" });
test.setTimeout(180_000);

for (const theme of THEMES) {
  for (const viewport of VIEWPORTS) {
    test(`answer ${theme} ${viewport.name}px`, async ({ browser, request }) => {
      const context = await browser.newContext({
        viewport: { width: 1280, height: 800 },
        colorScheme: theme,
        reducedMotion: "reduce",
        storageState: USER_STATE,
      });
      const page = await context.newPage();
      await page.goto("/app");
      const library = page.getByRole("complementary", { name: "Library" });
      await expect(library.getByText("Opening your library")).toHaveCount(0);
      const name = `Answer ${theme} ${viewport.name}.pdf`;
      await library.locator('input[type="file"]').setInputFiles(testPdf("normal", name));
      const row = library.getByTestId("library-paper").filter({ hasText: name });
      await expect(row).toContainText("Uploaded, waiting to be processed");
      const session = await sessionFromCookies(await context.cookies());
      const found = await request.get(
        `${supabaseUrl()}/rest/v1/papers?select=id&original_filename=eq.${encodeURIComponent(name)}`,
        { headers: asSession(session) },
      );
      const [{ id }] = (await found.json()) as { id: string }[];
      expect((await runWorker(id)).result).toBe("ready");

      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await page.locator("#question").fill("How does retrieval augmented generation work?");
      const turn = page.getByTestId("turn").first();
      await oneQuestionAtATime(async () => {
        await page.getByRole("button", { name: "Ask", exact: true }).click();
        await expect(turn).toHaveAttribute("data-status", "answered", { timeout: 60_000 });
      });
      await turn.locator("button[data-citation-chip]").first().click();
      await page.waitForTimeout(400);
      await page.screenshot({ path: path.join(SHOTS, `answer-${theme}-${viewport.name}.png`) });
      expect(await serious(page)).toEqual([]);

      await page.keyboard.press("Escape");
      await page.setViewportSize({ width: 1280, height: 800 });
      await library.getByRole("button", { name: `Delete ${name}` }).click();
      await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
      await expect(row).toHaveCount(0);
      await context.close();
    });
  }
}

// States a live run cannot make on demand: the "not found" note, the paused message, and a chip
// for a paper with no author or year. The API's reply is intercepted, so none spends a question.
const STATES = [
  {
    name: "not-found",
    reply: {
      status: 200,
      contentType: "application/x-ndjson",
      body: JSON.stringify({ type: "final", answer: NOT_FOUND }) + "\n",
    },
    shows: "Not in the passages LitLens found:",
  },
  {
    name: "paused",
    reply: {
      status: 429,
      contentType: "application/json",
      body: JSON.stringify({ detail: { code: "provider_exhausted" } }),
    },
    shows: "Live questions are paused",
  },
  {
    name: "title-chip",
    reply: finalOnly(NO_AUTHOR_ANSWER),
    shows: "Attention Is All You Need, p. 3",
    // Opens the Source panel, which names the paper the same way.
    chooseChip: true,
  },
];

for (const theme of THEMES) {
  for (const viewport of VIEWPORTS) {
    for (const state of STATES) {
      test(`question ${state.name} ${theme} ${viewport.name}px`, async ({ browser }) => {
        const context = await browser.newContext({
          viewport: { width: viewport.width, height: viewport.height },
          colorScheme: theme,
          reducedMotion: "reduce",
          storageState: USER_STATE,
        });
        const page = await context.newPage();
        await page.route("**/api/v1/questions", (route) => route.fulfill(state.reply));
        await page.goto("/app");
        await page.locator("#question").fill("How is faithfulness computed?");
        await page.getByRole("button", { name: "Ask", exact: true }).click();
        await expect(page.getByTestId("turn").first()).toContainText(state.shows);
        if (state.chooseChip) {
          await page.locator("button[data-citation-chip]").first().click();
          await page.waitForTimeout(400);
        }
        await page.screenshot({
          path: path.join(SHOTS, `question-${state.name}-${theme}-${viewport.name}.png`),
        });
        expect(await serious(page)).toEqual([]);
        await context.close();
      });
    }
  }
}
