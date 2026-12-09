import AxeBuilder from "@axe-core/playwright";
import { type Locator, type Page, expect, test } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { finalOnly } from "./support/answers";
import { PREPARED, SUGGESTED, mockDemoLibrary } from "./support/demo";
import { USER_STATE } from "./support/env";
import { addPaper, answerCiting, type StoredChunk } from "./support/library";
import { demoPaper } from "./support/worker";

// The source drawer and its PDF viewer (D38), on real stored files: uploaded, processed by the
// real worker, read back through a signed URL. Only the model's reply is canned.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");
const source = (page: Page, wide: boolean): Locator =>
  wide
    ? page.getByRole("complementary", { name: "Source" })
    : page.getByRole("dialog", { name: "Source" });

async function ask(page: Page, reply: ReturnType<typeof answerCiting>) {
  await page.route("**/api/v1/questions", (route) => route.fulfill(finalOnly(reply)));
  await page.locator("#question").fill(reply.question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByTestId("turn").first()).toHaveAttribute("data-status", "answered");
}

/** Dark pixels on the drawn page: zero would mean a blank canvas. */
const ink = (canvas: Locator) =>
  canvas.evaluate((el: HTMLCanvasElement) => {
    const { data } = el.getContext("2d")!.getImageData(0, 0, el.width, el.height);
    let dark = 0;
    for (let i = 0; i < data.length; i += 4) if (data[i + 3] > 200 && data[i] < 100) dark++;
    return dark;
  });

async function noSeriousIssues(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const bad = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual(
    [],
  );
}

test.describe("the source drawer on your own paper", { tag: "@ci" }, () => {
  test.use({ storageState: USER_STATE, reducedMotion: "reduce" });
  test.describe.configure({ mode: "serial" });
  test.setTimeout(180_000);

  let paper: Awaited<ReturnType<typeof addPaper>>;
  let cited: StoredChunk;

  test.beforeAll(async ({ browser, playwright }) => {
    test.setTimeout(180_000);
    const context = await browser.newContext({ storageState: USER_STATE });
    const request = await playwright.request.newContext();
    paper = await addPaper(
      await context.newPage(),
      request,
      `viewer-${crypto.randomUUID().slice(0, 8)}.pdf`,
    );
    // Page 2, so opening at the first page by mistake cannot pass.
    cited = paper.chunks.find((c) => c.page_start === 2)!;
    expect(cited, "the test paper has a passage on page 2").toBeTruthy();
    await context.close();
    await request.dispose();
  });

  test.afterAll(async ({ browser }) => {
    const context = await browser.newContext({ storageState: USER_STATE });
    const page = await context.newPage();
    await page.goto("/app");
    const bin = page
      .getByRole("complementary", { name: "Library" })
      .getByTestId("library-paper")
      .filter({ hasText: "viewer-" })
      .getByRole("button", { name: /^Delete viewer-/ });
    await expect(bin.first()).toBeVisible();
    await bin.first().click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await context.close();
  });

  for (const viewport of VIEWPORTS) {
    const wide = viewport.width >= 1024;
    test(`a chip opens the cited page with a highlight (${viewport.name}px)`, async ({ page }) => {
      await page.setViewportSize(viewport);
      const fetched: string[] = [];
      const scripts: Promise<string>[] = [];
      page.on("request", (r) => fetched.push(r.url()));
      page.on("response", (r) => {
        if (r.request().resourceType() === "script") scripts.push(r.text().catch(() => ""));
      });
      await page.goto("/app");
      await ask(page, answerCiting([cited]));
      await expect(page.getByTestId("citation-hint")).toHaveText(
        "Choose a highlighted citation to see its passage.",
      );
      await expect(source(page, wide)).toHaveCount(0);
      // PDF.js and the file wait for the drawer.
      expect(fetched.filter((u) => u.includes("/pdfjs/") || u.includes("/storage/"))).toEqual([]);
      // Nor is the library's code: no script loaded so far contains it.
      expect((await Promise.all(scripts)).filter((t) => t.includes("GlobalWorkerOptions"))).toEqual(
        [],
      );

      const chip = page.locator("#conversation button[data-citation-chip]");
      await chip.click();
      const drawer = source(page, wide);
      const pdfPage = drawer.getByTestId("pdf-page");
      await expect(pdfPage).toHaveAttribute("data-page", "2", { timeout: 30_000 });
      await expect(drawer.getByTestId("pdf-page-number")).toHaveText("Page 2 of 3");
      await expect(pdfPage).toHaveAttribute("data-method", /^(boxes|text)$/);
      expect(await ink(drawer.locator("canvas"))).toBeGreaterThan(500);
      // ...and it arrives only once the drawer has been opened.
      expect(
        (await Promise.all(scripts)).filter((t) => t.includes("GlobalWorkerOptions")).length,
      ).toBeGreaterThan(0);
      expect(fetched.some((u) => u.includes("/storage/v1/object/sign/papers/"))).toBe(true);

      // The highlight is the true yellow, and sits on the passage: below the section heading
      // and above the figure caption of the test page (fractions of its height).
      const marks = drawer.getByTestId("pdf-highlight");
      await expect(marks.first()).toBeVisible();
      await expect(marks.first()).toHaveCSS("background-color", "rgb(255, 225, 77)");
      await expect(marks.first()).toHaveCSS("opacity", "1");
      const box = (await pdfPage.boundingBox())!;
      for (const mark of await marks.all()) {
        const m = (await mark.boundingBox())!;
        expect((m.y - box.y) / box.height).toBeGreaterThan(0.09);
        expect((m.y + m.height - box.y) / box.height).toBeLessThan(0.5);
      }
      // At fit width nothing scrolls sideways.
      const region = drawer.getByRole("region", { name: "PDF page" });
      expect(await region.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);

      await page.keyboard.press("Escape");
      await expect(source(page, wide)).toHaveCount(0);
      await expect(chip).toBeFocused();

      // Again, closed with the button this time; the file is not downloaded twice.
      await chip.click();
      await expect(source(page, wide).getByTestId("pdf-highlight").first()).toBeVisible();
      await source(page, wide).getByRole("button", { name: "Close source" }).click();
      await expect(source(page, wide)).toHaveCount(0);
      await expect(chip).toBeFocused();
      expect(fetched.filter((u) => u.includes("/storage/v1/object/sign/papers/"))).toHaveLength(2);
    });
  }

  test("a passage that is not on the page gets its text, never a highlight", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/app");
    const elsewhere = {
      ...cited,
      chunk_id: crypto.randomUUID(), // no stored boxes either
      text: `Completely unrelated words about migratory birds and their winter routes. ${"x".repeat(300)}`,
    };
    await ask(page, answerCiting([elsewhere]));
    await page.locator("#conversation button[data-citation-chip]").click();
    const drawer = source(page, true);
    await expect(drawer.getByTestId("pdf-page")).toHaveAttribute("data-method", "none", {
      timeout: 30_000,
    });
    await expect(drawer.getByTestId("pdf-page")).toHaveAttribute("data-page", "2");
    await expect(drawer.getByTestId("pdf-highlight")).toHaveCount(0);
    await expect(drawer.getByTestId("no-highlight")).toBeVisible();
    await expect(drawer.getByText("migratory birds").first()).toBeVisible();
    // A long unbroken string wraps: no sideways scrollbar anywhere in the drawer.
    const wider = await drawer.evaluate((root) =>
      [root, ...root.querySelectorAll<HTMLElement>("*")]
        .filter((el) => ["auto", "scroll"].includes(getComputedStyle(el).overflowX))
        .filter((el) => el.scrollWidth > el.clientWidth)
        .map((el) => el.outerHTML.slice(0, 80)),
    );
    expect(wider).toEqual([]);
  });

  for (const viewport of VIEWPORTS) {
    const wide = viewport.width >= 1024;
    test(`any paper opens from the library (${viewport.name}px)`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await page.goto("/app");
      const libraryButton = page.getByRole("button", { name: "Library", exact: true });
      if (!wide) await libraryButton.click();
      const library = wide
        ? page.getByRole("complementary", { name: "Library" })
        : page.getByRole("dialog", { name: "Library" });
      const row = library
        .locator("[data-opens-source]")
        .filter({ hasText: /viewer-|A Small Study/ });
      await row.first().click();
      const drawer = source(page, wide);
      await expect(drawer.getByTestId("pdf-page")).toHaveAttribute("data-page", "1", {
        timeout: 30_000,
      });
      await expect(drawer.getByTestId("pdf-highlight")).toHaveCount(0);
      await drawer.getByRole("button", { name: "Next page" }).click();
      await expect(drawer.getByTestId("pdf-page")).toHaveAttribute("data-page", "2");
      await drawer.getByRole("button", { name: "Zoom in" }).click();
      await expect
        .poll(async () => (await drawer.getByTestId("pdf-page").boundingBox())!.width)
        .toBeGreaterThan((await drawer.boundingBox())!.width);
      await page.keyboard.press("Escape");
      await expect(drawer).toHaveCount(0);
      await expect(wide ? row.first() : libraryButton).toBeFocused();
    });
  }

  test("a file that cannot be fetched says so, and can be tried again", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/app");
    await ask(page, answerCiting([cited]));
    await page.route("**/storage/v1/object/sign/papers/**", (route) =>
      route.fulfill({ status: 400, json: { message: "Object not found" } }),
    );
    await page.locator("#conversation button[data-citation-chip]").click();
    const drawer = source(page, true);
    await expect(drawer.getByTestId("pdf-problem")).toContainText("could not be found");
    await expect(drawer.getByText(cited.text.slice(0, 40)).first()).toBeVisible();
    await page.unroute("**/storage/v1/object/sign/papers/**");
    await drawer.getByRole("button", { name: "Try again" }).click();
    await expect(drawer.getByTestId("pdf-highlight").first()).toBeVisible({ timeout: 30_000 });
  });

  for (const theme of THEMES) {
    for (const viewport of VIEWPORTS) {
      test(`screenshot and axe, drawer open ${theme} ${viewport.name}px`, async ({ browser }) => {
        const context = await browser.newContext({
          viewport: { width: viewport.width, height: viewport.height },
          colorScheme: theme,
          reducedMotion: "reduce",
          storageState: USER_STATE,
        });
        const page = await context.newPage();
        await page.goto("/app");
        await ask(page, answerCiting([cited]));
        await page.locator("#conversation button[data-citation-chip]").click();
        const drawer = source(page, viewport.width >= 1024);
        await expect(drawer.getByTestId("pdf-highlight").first()).toBeVisible({ timeout: 30_000 });
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({
          path: path.join(SHOTS, `source-pdf-${theme}-${viewport.name}.png`),
        });
        await noSeriousIssues(page);
        await context.close();
      });
    }
  }
});

test.describe("a demo paper for a visitor without an account", { tag: "@ci" }, () => {
  const ARXIV = "0000.00002"; // its own, apart from demo.spec's
  test.setTimeout(180_000);

  test("opens from the library through a signed URL", async ({ page }) => {
    demoPaper("add", ARXIV);
    try {
      await page.setViewportSize({ width: 1280, height: 800 });
      const signed = page.waitForResponse("**/storage/v1/object/sign/papers/demo/**");
      await page.goto("/demo");
      await page
        .getByRole("complementary", { name: "Library" })
        .getByRole("button", { name: new RegExp(`Browser test demo paper ${ARXIV}`) })
        .click();
      expect((await signed).status()).toBe(200);
      await expect(source(page, true).getByTestId("pdf-page")).toHaveAttribute("data-page", "1", {
        timeout: 30_000,
      });
      expect(await ink(source(page, true).locator("canvas"))).toBeGreaterThan(500);
    } finally {
      demoPaper("remove", ARXIV);
    }
  });
});

test.describe("suggested questions after the first", { tag: "@ci" }, () => {
  for (const viewport of VIEWPORTS) {
    test(`wait behind a button, by click and keyboard (${viewport.name}px)`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await mockDemoLibrary(page);
      await page.route("**/api/v1/questions", (route) => route.fulfill(finalOnly(PREPARED)));
      await page.goto("/demo");
      const button = page.getByRole("button", { name: "Suggested questions" });
      // On an empty page they are simply there, with no button.
      await expect(page.getByTestId("suggested-question")).toHaveCount(SUGGESTED.length);
      await expect(button).toHaveCount(0);
      await page.getByRole("button", { name: SUGGESTED[0] }).click();

      await expect(page.getByTestId("suggested-question")).toHaveCount(0);
      await expect(button).toHaveAttribute("aria-expanded", "false");
      await button.hover();
      await expect(page.getByTestId("suggested-question")).toHaveCount(0);
      await button.focus();
      await page.keyboard.press("Enter");
      await expect(button).toHaveAttribute("aria-expanded", "true");
      await expect(page.getByTestId("suggested-question")).toHaveCount(SUGGESTED.length);
      await noSeriousIssues(page);
      await page.keyboard.press("Tab");
      await page.keyboard.press("Escape");
      await expect(button).toHaveAttribute("aria-expanded", "false");
      await expect(button).toBeFocused();
      await button.click();
      await page.getByRole("button", { name: SUGGESTED[1] }).click();
      await expect(page.getByTestId("suggested-question")).toHaveCount(0);
      await expect(page.getByTestId("turn")).toHaveCount(2);
      // One hint, under the first answer only.
      await expect(page.getByTestId("citation-hint")).toHaveCount(1);
    });
  }
});
