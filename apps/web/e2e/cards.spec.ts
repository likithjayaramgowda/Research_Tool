import AxeBuilder from "@axe-core/playwright";
import { type Page, expect, test } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { addPaper } from "./support/library";
import { newUserCookies } from "./support/supabase";

// Paper cards (slice 3.1): the real API with the scripted model, and mocked refusals.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");
const CARD = "**/api/v1/papers/*/card";

async function student(page: Page) {
  const cookies = await newUserCookies();
  await page
    .context()
    .addCookies(
      cookies.map((c) => ({ ...c, domain: "localhost", path: "/", sameSite: "Lax" as const })),
    );
}

const cardsTab = (page: Page) => page.getByRole("tab", { name: "Paper cards" });

test.describe("paper cards", { tag: "@ci" }, () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("makes a card with citations, shows Not found for empty fields, and remakes it", async ({
    page,
    request,
  }) => {
    await student(page);
    await addPaper(page, request, "card-paper.pdf");
    await page.goto("/app");
    await cardsTab(page).click();
    await expect(page.getByTestId("no-card")).toHaveCount(1);
    await page.getByRole("button", { name: /^Make card/ }).click();
    const card = page.getByTestId("paper-card");
    await expect(card).toHaveCount(1);
    await expect(card).toContainText("Not found in the passages LitLens read.");
    await expect(card).toContainText("Written by AI from this paper.");
    // The scripted second reader read it: no "Not double-checked", and no warning on a good card.
    await expect(card).not.toContainText("Not double-checked");
    await expect(page.getByTestId("card-note")).toHaveCount(0);
    await expect(page.getByTestId("cards-left")).toContainText("9");
    await page.getByRole("button", { name: /^Remake card/ }).click();
    await expect(page.getByTestId("cards-left")).toContainText("8");
    await expect(page.getByTestId("paper-card")).toHaveCount(1);
    await page.getByRole("tab", { name: "Comparison table" }).click();
    await expect(page.getByTestId("table-row")).toHaveCount(1);
  });

  test("a doubted sentence stays with its note, and an unchecked card says so", async ({
    page,
    request,
  }) => {
    await student(page);
    const paper = await addPaper(page, request, "card-warned.pdf");
    await page.goto("/app");
    await cardsTab(page).click();
    const cited = paper.chunks[0].chunk_id;
    await page.route(CARD, (route) =>
      route.fulfill({
        status: 200,
        json: {
          status: "made",
          message: null,
          paper_id: paper.id,
          fields: {
            question: [{ id: "question1", text: "A first sentence.", citations: [cited] }],
            method: [],
            data: [
              {
                id: "data1",
                text: "A doubted sentence.",
                citations: [cited],
                note: "The passage does not give this number.",
              },
            ],
            findings: [],
            limitations: [],
          },
          left_out: [],
          checked: "none",
          flagged: 1,
          sources: paper.chunks.map((c) => ({ ...c })),
          papers: [],
          removed: 0,
          remaining: 7,
          model: "m",
          prompt_version: "card@3",
          usage: null,
        },
      }),
    );
    await page.getByRole("button", { name: /^Make card/ }).click();
    const card = page.getByTestId("paper-card");
    await expect(card).toContainText("A doubted sentence.");
    await expect(page.getByTestId("card-note")).toHaveCount(1);
    await expect(page.getByTestId("card-note")).toContainText(
      "Check this one: The passage does not give this number.",
    );
    await expect(page.getByTestId("card-provenance")).toContainText("Not double-checked.");
    await paper.remove();
  });

  test("says so when the allowance is spent", async ({ page, request }) => {
    await student(page);
    await addPaper(page, request, "card-refused.pdf");
    await page.goto("/app");
    await cardsTab(page).click();
    await page.route(CARD, (route) =>
      route.fulfill({ status: 429, json: { detail: { code: "allowance_spent" } } }),
    );
    await page.getByRole("button", { name: /^Make card/ }).click();
    await expect(page.getByTestId("no-card").getByRole("alert")).toContainText(
      "used all of today's cards",
    );
    await expect(page.getByTestId("paper-card")).toHaveCount(0);
  });

  for (const theme of THEMES) {
    test(`screenshots and axe, ${theme}`, async ({ page, request }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await student(page);
      await addPaper(page, request, `shot-${theme}.pdf`);
      await page.goto("/app");
      await cardsTab(page).click();
      await page.getByRole("button", { name: /^Make card/ }).click();
      await expect(page.getByTestId("paper-card")).toHaveCount(1);
      for (const viewport of VIEWPORTS) {
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        // The library is a dialog on a phone: the cards sit on the page behind it either way.
        const wide = viewport.width >= 1024;
        const tabs: [string, string][] = [
          ["cards", "Cards"],
          ["table", "Comparison table"],
        ];
        for (const [name, label] of tabs) {
          await page.getByRole("tab", { name: label, exact: true }).click();
          await page.evaluate(() => document.fonts.ready);
          await page.waitForTimeout(300);
          const shown = name === "table" && !wide ? "paper-card" : undefined;
          if (shown) await expect(page.getByTestId(shown).first()).toBeVisible();
          await page.screenshot({
            path: path.join(SHOTS, `cards-${name}-${theme}-${viewport.name}.png`),
          });
          const axe = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
            .analyze();
          expect(axe.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
          const overflow = await page.evaluate(
            () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
          );
          expect(overflow).toBe(0);
        }
      }
    });
  }
});
