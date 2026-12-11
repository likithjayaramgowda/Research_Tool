import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import path from "node:path";

import { finalOnly } from "./support/answers";
import { DEMO_PAPERS, PREPARED, RAG_TOPIC, SUGGESTED, mockDemoLibrary } from "./support/demo";
import { demoPaper } from "./support/worker";

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");

test.describe("the demo desk", { tag: "@ci" }, () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("lists the real papers with their licences and no sample answer", async ({ page }) => {
    await mockDemoLibrary(page);
    const read = page.waitForRequest("**/rest/v1/papers?*");
    await page.goto("/demo");
    // The mock answers with every column whatever is asked, so check what is asked.
    const columns = new URL((await read).url()).searchParams.get("select")!.split(",");
    expect(columns).toEqual(expect.arrayContaining(["arxiv_id", "journal", "authors", "year"]));
    const library = page.getByRole("complementary", { name: "Library" });
    await expect(library.getByTestId("demo-paper")).toHaveCount(DEMO_PAPERS.length);
    const first = library.getByTestId("demo-paper").first();
    await expect(first.getByRole("link", { name: /^CC BY 4\.0/ })).toHaveAttribute(
      "href",
      "http://creativecommons.org/licenses/by/4.0/",
    );
    await expect(first.getByRole("link", { name: /^arXiv/ })).toHaveAttribute(
      "href",
      /^https:\/\/arxiv\.org\/abs\/\d{4}\.\d{5}v\d$/,
    );
    await expect(page.getByTestId("suggested-question")).toHaveText(SUGGESTED);
    await expect(page.getByText("Sample library")).toHaveCount(0);
    await expect(page.getByText("Sample answer")).toHaveCount(0);
    // No cards or gaps until there is real data for them: no tab bar at all.
    await expect(page.getByRole("tab")).toHaveCount(0);
    await expect(page.getByRole("tabpanel")).toHaveCount(0);
  });

  test("reads its papers and its questions once each", async ({ page }) => {
    await mockDemoLibrary(page);
    const reads: string[] = [];
    page.on("request", (request) => {
      const found = /\/rest\/v1\/(papers|demo_answers)\?/.exec(request.url());
      if (found) reads.push(found[1]);
    });
    await page.goto("/demo");
    await expect(page.getByTestId("suggested-question").first()).toBeVisible();
    await expect(page.getByTestId("demo-paper").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(reads.sort()).toEqual(["demo_answers", "papers"]);
  });

  test("a suggested question shows its prepared answer and its source", async ({ page }) => {
    await mockDemoLibrary(page);
    const asked: unknown[] = [];
    await page.route("**/api/v1/questions", (route) => {
      asked.push(route.request().postDataJSON());
      return route.fulfill(finalOnly(PREPARED));
    });
    await page.goto("/demo");
    await page.getByRole("button", { name: SUGGESTED[0] }).click();
    expect(asked).toEqual([{ question: SUGGESTED[0], scope: "demo", topic_id: RAG_TOPIC.id }]);
    const turn = page.getByTestId("turn").first();
    await expect(turn.getByTestId("precomputed-note")).toBeVisible();
    const reference = turn.locator("[data-reference]");
    await expect(reference).toContainText(
      `arXiv. https://doi.org/10.48550/arXiv.${DEMO_PAPERS[0].arxiv_id}`,
    );
    await expect(reference.locator("[data-reference-gap]")).toHaveCount(0);
    await turn.locator("button[data-citation-chip]").click();
    await expect(page.getByRole("complementary", { name: "Source" })).toContainText(
      "Test passage for the prepared answer.",
    );
  });

  test("a long reference link wraps inside its card on a narrow phone", async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 700 });
    await mockDemoLibrary(page);
    await page.route("**/api/v1/questions", (route) => route.fulfill(finalOnly(PREPARED)));
    await page.goto("/demo");
    await page.getByRole("button", { name: SUGGESTED[0] }).click();
    const reference = page.locator("[data-reference]");
    await expect(reference).toBeVisible();
    expect(await reference.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(
      0,
    );
  });

  test("with nothing published there is no suggestions section", async ({ page }) => {
    await mockDemoLibrary(page, []);
    await page.goto("/demo");
    await expect(page.getByTestId("demo-paper").first()).toBeVisible();
    await expect(page.getByText("Suggested questions")).toHaveCount(0);
  });

  test("papers that cannot be read say so", async ({ page }) => {
    await page.route("**/rest/v1/papers?*", (route) => route.fulfill({ status: 500, json: {} }));
    await page.goto("/demo");
    await expect(
      page.getByRole("complementary", { name: "Library" }).getByRole("alert"),
    ).toContainText("could not be read");
  });

  // Nothing mocked: an anonymous session, the real API, database, worker and search, and the
  // scripted model. The visitor has no library, so the words can only come from the demo.
  test("a visitor's own question is answered from the demo collection", async ({ page }) => {
    test.setTimeout(180_000);
    demoPaper("add");
    try {
      await page.goto("/demo");
      await expect(page.getByTestId("allowance")).toHaveText("3 questions left today");
      await page.locator("#question").fill("How does retrieval augmented generation work?");
      await page.getByRole("button", { name: "Ask", exact: true }).click();
      const turn = page.getByTestId("turn").first();
      await expect(turn).toHaveAttribute("data-status", "answered", { timeout: 60_000 });
      await expect(turn).toContainText("retrieval augmented");
      await expect(turn.getByTestId("precomputed-note")).toHaveCount(0);
      await expect(page.getByTestId("allowance")).toHaveText("2 questions left today");
    } finally {
      demoPaper("remove");
    }
  });
});

for (const theme of ["light", "dark"] as const) {
  for (const [name, width, height] of [
    ["1280", 1280, 800],
    ["390", 390, 844],
  ] as const) {
    test.describe(`demo answer, ${theme} ${name}`, () => {
      test.use({ viewport: { width, height }, colorScheme: theme, reducedMotion: "reduce" });

      test("screenshot and axe with a prepared answer open", async ({ page }) => {
        await mockDemoLibrary(page);
        await page.route("**/api/v1/questions", (route) => route.fulfill(finalOnly(PREPARED)));
        await page.goto("/demo");
        await page.getByRole("button", { name: SUGGESTED[0] }).click();
        await expect(page.getByTestId("precomputed-note")).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: path.join(SHOTS, `demo-answer-${theme}-${name}.png`) });
        const results = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze();
        expect(
          results.violations.filter((v) => v.impact === "serious" || v.impact === "critical"),
        ).toEqual([]);
      });
    });
  }
}
