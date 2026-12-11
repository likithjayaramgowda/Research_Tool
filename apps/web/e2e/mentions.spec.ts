import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import path from "node:path";

import { finalOnly } from "./support/answers";
import { DEMO_PAPERS, PREPARED, RAG_TOPIC, mockDemoLibrary } from "./support/demo";

// @-mentions (slice 2.8, D37): the picker on the demo with a canned API. Once through the whole
// app with a really uploaded paper is in ask.spec.ts.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");
const box = (page: Page) => page.locator("#question");
const picker = (page: Page) => page.getByTestId("mention-picker");
const options = (page: Page) => picker(page).getByRole("option");
const chips = (page: Page) => page.getByTestId("mention-chip");
const id = (name: string) => DEMO_PAPERS.find((p) => p.title.startsWith(name))!.id;

/** The demo with a canned answer; returns what the page sends to the API. */
async function demo(page: Page, answer: object = PREPARED) {
  await mockDemoLibrary(page);
  const asked: Record<string, unknown>[] = [];
  await page.route("**/api/v1/questions", (route) => {
    asked.push(route.request().postDataJSON() as Record<string, unknown>);
    return route.fulfill(finalOnly(answer));
  });
  await page.goto("/demo");
  // The box is on screen before React has hydrated it; typing in that gap is lost.
  await expect(page.getByTestId("suggested-question").first()).toBeVisible();
  return asked;
}

/** Types "@query" and presses Enter on the first match. */
async function mention(page: Page, query: string) {
  await box(page).pressSequentially(`@${query}`);
  await expect(options(page).first()).toContainText(new RegExp(query, "i"));
  await page.keyboard.press("Enter");
}

test.describe("the @ picker", { tag: "@ci" }, () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("@ lists the papers by short title, filters, and works from the keyboard", async ({
    page,
  }) => {
    const asked = await demo(page);
    await box(page).pressSequentially("@");
    await expect(options(page)).toHaveCount(DEMO_PAPERS.length);
    await expect(options(page).filter({ hasText: "Ragas" }).first()).toBeVisible();
    await expect(page.getByTestId("mention-status")).toContainText(
      `${DEMO_PAPERS.length} papers. Up and down arrows`,
    );

    await box(page).pressSequentially("retrieval");
    const count = await options(page).count();
    expect(count).toBeGreaterThan(1);
    expect(count).toBeLessThan(DEMO_PAPERS.length);

    // The arrows move, and the box says which option is current.
    const current = async () => {
      const active = await box(page).getAttribute("aria-activedescendant");
      return page.locator(`[id="${active}"]`);
    };
    await expect(await current()).toHaveText((await options(page).nth(0).textContent())!);
    await page.keyboard.press("ArrowDown");
    await expect(options(page).nth(1)).toHaveAttribute("aria-selected", "true");
    await expect(await current()).toHaveText((await options(page).nth(1).textContent())!);
    await page.keyboard.press("ArrowUp");
    await page.keyboard.press("ArrowUp"); // wraps to the last
    await expect(options(page).nth(count - 1)).toHaveAttribute("aria-selected", "true");

    for (let i = 0; i < "retrieval".length; i++) await page.keyboard.press("Backspace");
    await box(page).pressSequentially("ragas");
    await expect(options(page)).toHaveCount(1);
    await page.keyboard.press("Enter");
    await expect(picker(page)).toHaveCount(0);
    await expect(chips(page)).toHaveText(["@Ragas"]);
    await expect(box(page)).toHaveValue("Ragas ");
    await expect(box(page)).toBeFocused();

    await box(page).pressSequentially("and ");
    await mention(page, "ARES");
    await box(page).pressSequentially("compare faithfulness");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByTestId("turn")).toHaveCount(1);
    expect(asked).toEqual([
      {
        question: "Ragas and ARES compare faithfulness",
        scope: "demo",
        topic_id: RAG_TOPIC.id,
        paper_ids: [id("Ragas"), id("ARES")],
      },
    ]);

    // The chips stay for a follow-up, which asks the same papers.
    await expect(box(page)).toHaveValue("");
    await expect(chips(page)).toHaveCount(2);
    await box(page).fill("and how do they differ?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByTestId("turn")).toHaveCount(2);
    expect(asked[1]).toEqual({
      question: "and how do they differ?",
      scope: "demo",
      topic_id: RAG_TOPIC.id,
      paper_ids: [id("Ragas"), id("ARES")],
    });
  });

  test("a chip can be removed from the keyboard, and then is not sent", async ({ page }) => {
    const asked = await demo(page);
    await mention(page, "ragas");
    await page.getByRole("button", { name: /^Remove Ragas:/ }).focus();
    await page.keyboard.press("Enter");
    await expect(chips(page)).toHaveCount(0);
    await expect(box(page)).toBeFocused();
    await expect(page.getByTestId("mention-status")).toContainText("Removed Ragas");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByTestId("turn")).toHaveCount(1);
    expect(asked).toEqual([{ question: "Ragas", scope: "demo", topic_id: RAG_TOPIC.id }]);
  });

  test("Escape closes the list and leaves the words; Tab then moves on", async ({ page }) => {
    await demo(page);
    await box(page).pressSequentially("@ar");
    await expect(picker(page)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(picker(page)).toHaveCount(0);
    await box(page).pressSequentially("es");
    await expect(picker(page)).toHaveCount(0);
    await expect(box(page)).toHaveValue("@ares");
    await page.keyboard.press("Tab");
    await expect(box(page)).not.toBeFocused();
    await expect(chips(page)).toHaveCount(0);
  });

  test("an email address or plain words open nothing", async ({ page }) => {
    await demo(page);
    await box(page).pressSequentially("write to me@uni.edu");
    await expect(picker(page)).toHaveCount(0);
    await box(page).fill("");
    await box(page).pressSequentially("@nothinglikethis");
    await expect(picker(page)).toContainText("No ready paper matches.");
  });

  test("a sixth paper cannot be added, and it says why", async ({ page }) => {
    await demo(page);
    for (const name of ["Ragas", "ARES", "RAGBench", "RAGChecker", "Dense"]) {
      await mention(page, name);
    }
    await expect(chips(page)).toHaveCount(5);
    await box(page).pressSequentially("@");
    await expect(picker(page)).toContainText("at most 5 papers");
    await expect(options(page)).toHaveCount(0);
  });

  test("a paper with nothing relevant is named beside the answer", async ({ page }) => {
    await demo(page, {
      ...PREPARED,
      precomputed: false,
      nothing_relevant_in: [{ id: "p9", title: "Ragas: Automated Evaluation" }],
    });
    await box(page).fill("What do these say?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByTestId("nothing-relevant")).toHaveText(
      "Nothing relevant found in Ragas",
    );
  });

  test("a question without @ is sent exactly as before", async ({ page }) => {
    const asked = await demo(page);
    await box(page).fill("How can hallucinations be detected?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByTestId("turn")).toHaveCount(1);
    expect(asked).toEqual([
      { question: "How can hallucinations be detected?", scope: "demo", topic_id: RAG_TOPIC.id },
    ]);
  });

  for (const theme of ["light", "dark"] as const) {
    for (const width of [390, 1280]) {
      // The demo's longest names. With no authors, the citation chip names the paper by its title,
      // and a chip never wraps, so this is where a phone screen would overflow.
      test(`the longest short title fits, ${theme} ${width}px`, async ({ page }) => {
        const named = "Making Retrieval-Augmented Language Models Robust…";
        const short = "Making Retrieval-Augmented…";
        const paper = { ...DEMO_PAPERS.find((p) => p.title.startsWith("Making"))!, authors: [] };
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
        await demo(page, {
          ...PREPARED,
          precomputed: false,
          sources: [{ ...PREPARED.sources[0], paper_id: paper.id, page_start: 12, page_end: 12 }],
          papers: [paper],
        });
        await mention(page, "making");
        await expect(chips(page)).toHaveText([`@${named}`]);
        await box(page).pressSequentially("is about what?");
        await page.getByRole("button", { name: "Ask", exact: true }).click();
        const cited = page.locator("[data-citation-chip]").filter({ hasText: short }).first();
        await expect(cited).toBeVisible();
        const edge = await cited.evaluate((chip) => chip.getBoundingClientRect().right);
        expect(edge).toBeLessThanOrEqual(width);
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        expect(overflow).toBe(0);
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({
          path: path.join(SHOTS, `long-title-${theme}-${width}.png`),
          animations: "disabled",
        });
      });
    }
  }

  for (const theme of ["light", "dark"] as const) {
    for (const width of [390, 1280]) {
      test(`screenshot and axe, picker open ${theme} ${width}px`, async ({ page }) => {
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
        await demo(page);
        await mention(page, "ragas");
        await box(page).pressSequentially("and @a");
        await expect(options(page).first()).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({
          path: path.join(SHOTS, `mention-picker-${theme}-${width}.png`),
          animations: "disabled",
        });
        const { violations } = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          // The open list covers part of the buttons behind it, which reads as a small target.
          // The scan below, with the list closed, checks target sizes.
          .disableRules(["target-size"])
          .analyze();
        expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
        await page.keyboard.press("Escape");
        await expect(picker(page)).toHaveCount(0);
        await expect(chips(page)).toHaveCount(1);
        const closed = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze();
        expect(closed.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        expect(overflow).toBe(0);
      });
    }
  }
});

test.describe("on a phone, by tapping", { tag: "@ci" }, () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test("a tap on a paper adds it and the cursor stays in the box", async ({ page }) => {
    await demo(page);
    await box(page).tap();
    await box(page).pressSequentially("@ares");
    await options(page).first().tap();
    await expect(chips(page)).toHaveText(["@ARES"]);
    await expect(box(page)).toBeFocused();
  });
});
