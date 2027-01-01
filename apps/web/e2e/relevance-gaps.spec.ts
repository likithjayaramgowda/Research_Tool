import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { addPaper } from "./support/library";
import { newUserCookies } from "./support/supabase";

// Relevance (slice 3.2) and research gaps (slice 3.3): the page against mocked API replies. The
// real logic is tested in Python; this proves the page shows, hides and words things correctly.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");
const RELEVANCE = "**/api/v1/topics/*/relevance";
const GAPS = "**/api/v1/papers/*/gaps";
const TOPIC = "Judging whether a RAG system's answers are faithful to its sources";

async function student(page: Page) {
  const cookies = await newUserCookies();
  await page
    .context()
    .addCookies(
      cookies.map((c) => ({ ...c, domain: "localhost", path: "/", sameSite: "Lax" as const })),
    );
}

async function saveTopic(page: Page, text: string) {
  await page.getByLabel("What are you researching?").fill(text);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
}

test.describe("relevance and gaps", { tag: "@ci" }, () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("checks a paper against the topic, and says when the topic has changed", async ({
    page,
    request,
  }) => {
    await student(page);
    const paper = await addPaper(page, request, "relevance-paper.pdf");
    await page.goto("/app");
    await expect(page.getByTestId("check-relevance")).toBeDisabled();
    await saveTopic(page, TOPIC);
    await page.route(RELEVANCE, (route) =>
      route.fulfill({
        status: 200,
        json: {
          results: [
            {
              paper_id: paper.id,
              status: "checked",
              verdict: "not-relevant",
              reason: "The passages read are about pricing, not faithfulness.",
              citations: [paper.chunks[0].chunk_id],
              topic: TOPIC,
            },
          ],
          remaining: 9,
        },
      }),
    );
    await page.getByTestId("check-relevance").click();
    await expect(page.getByTestId("relevance-word")).toHaveText("Not relevant");
    await expect(page.getByTestId("relevance-label")).toContainText("Based on the passages");
    await expect(page.getByTestId("relevance-earlier")).toHaveCount(0);
    await saveTopic(page, "Something else entirely");
    await expect(page.getByTestId("relevance-earlier")).toContainText("earlier topic");
    await paper.remove();
  });

  test("says so when the allowance is spent", async ({ page, request }) => {
    await student(page);
    const paper = await addPaper(page, request, "relevance-refused.pdf");
    await page.goto("/app");
    await saveTopic(page, TOPIC);
    await page.route(RELEVANCE, (route) =>
      route.fulfill({ status: 429, json: { detail: { code: "allowance_spent" } } }),
    );
    await page.getByTestId("check-relevance").click();
    await expect(page.getByText("used all of today's relevance checks").first()).toBeVisible();
    await expect(page.getByTestId("relevance-word")).toHaveCount(0);
    await paper.remove();
  });

  test("the gaps tab keeps the authors' words apart from LitLens's ideas", async ({
    page,
    request,
  }) => {
    await student(page);
    const paper = await addPaper(page, request, "gaps-paper.pdf");
    await page.goto("/app");
    await page.getByRole("tab", { name: "Research gaps" }).click();
    const tab = page.getByTestId("gaps-tab");
    await expect(tab.getByRole("heading", { name: "What the authors say" })).toBeVisible();
    await expect(
      tab.getByRole("heading", { name: "Ideas suggested by LitLens, not by the authors" }),
    ).toBeVisible();
    await expect(tab).toContainText("Others may already have worked on this.");
    // Gap Check is not built: no "Check this idea" anywhere.
    await expect(page.getByRole("button", { name: "Check this idea" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^Suggest ideas/ })).toBeDisabled();
    await page.route(GAPS, (route) =>
      route.fulfill({
        status: 200,
        json: {
          items: [
            {
              quote: "We leave a study of longer documents to future work.",
              label: "Longer documents left to future work",
              chunk: paper.chunks[0].chunk_id,
              page_start: 2,
            },
          ],
          remaining: 11,
        },
      }),
    );
    await page.getByRole("button", { name: /^Find stated gaps/ }).click();
    await expect(tab.locator("blockquote")).toContainText("future work");
    await expect(tab).toContainText("Longer documents left to future work");
    await paper.remove();
  });

  test("finding gaps says so when the allowance is spent", async ({ page, request }) => {
    await student(page);
    const paper = await addPaper(page, request, "gaps-refused.pdf");
    await page.goto("/app");
    await page.getByRole("tab", { name: "Research gaps" }).click();
    await page.route(GAPS, (route) =>
      route.fulfill({ status: 429, json: { detail: { code: "allowance_spent" } } }),
    );
    await page.getByRole("button", { name: /^Find stated gaps/ }).click();
    await expect(page.getByText("used all of today's gap searches")).toBeVisible();
    await paper.remove();
  });

  for (const theme of THEMES) {
    test(`screenshots and axe, ${theme}`, async ({ page, request }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await student(page);
      const paper = await addPaper(page, request, `rg-shot-${theme}.pdf`);
      await page.goto("/app");
      await saveTopic(page, TOPIC);
      await page.route(RELEVANCE, (route) =>
        route.fulfill({
          status: 200,
          json: {
            results: [
              {
                paper_id: paper.id,
                status: "checked",
                verdict: "relevant",
                reason: "It measures whether answers follow their sources.",
                citations: [paper.chunks[0].chunk_id],
                topic: TOPIC,
              },
            ],
            remaining: 9,
          },
        }),
      );
      await page.route(GAPS, (route) =>
        route.fulfill({
          status: 200,
          json: {
            items: [
              {
                quote: "We leave a study of longer documents to future work.",
                label: "Longer documents left to future work",
                chunk: paper.chunks[0].chunk_id,
                page_start: 2,
              },
            ],
            remaining: 11,
          },
        }),
      );
      await page.getByTestId("check-relevance").click();
      await expect(page.getByTestId("relevance-word")).toHaveText("Relevant");
      for (const viewport of VIEWPORTS) {
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await page.evaluate(() => document.fonts.ready);
        await page.waitForTimeout(300);
        await page.screenshot({
          path: path.join(SHOTS, `relevance-${theme}-${viewport.name}.png`),
        });
        const axe = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze();
        expect(axe.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
      }
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.getByRole("tab", { name: "Research gaps" }).click();
      await page.getByRole("button", { name: /^Find stated gaps/ }).click();
      await expect(page.getByTestId("gaps-tab").locator("blockquote")).toHaveCount(1);
      for (const viewport of VIEWPORTS) {
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await page.evaluate(() => document.fonts.ready);
        await page.waitForTimeout(300);
        await page.screenshot({ path: path.join(SHOTS, `gaps-${theme}-${viewport.name}.png`) });
        const axe = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze();
        expect(axe.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        expect(overflow).toBe(0);
      }
      await paper.remove();
    });
  }
});
