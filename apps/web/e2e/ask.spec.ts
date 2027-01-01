import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { finalOnly, NO_AUTHOR_ANSWER, NOT_FOUND } from "./support/answers";
import { USER_STATE } from "./support/env";
import { addPaper } from "./support/library";
import { oneQuestionAtATime } from "./support/one-question";
import { asSession, sessionFromCookies, supabaseUrl } from "./support/supabase";
import { runWorker, testPdf } from "./support/worker";

// Ask → streamed draft → checked answer → chip → Source panel, with a real paper processed by the
// real worker and the API answering from a scripted model (slice 2.3, ADR 0021). No Groq call.

const library = (page: Page) => page.getByRole("complementary", { name: "Library" });
const QUESTION = "How does retrieval augmented generation work?";

/** Uploads and processes one test paper; returns how to delete it again. */
async function uploadAndProcess(page: Page, request: APIRequestContext, name: string) {
  await page.goto("/app");
  await expect(library(page).getByText("Opening your library")).toHaveCount(0);
  await library(page).locator('input[type="file"]').setInputFiles(testPdf("normal", name));
  await expect(library(page).getByTestId("library-paper").filter({ hasText: name })).toContainText(
    "Uploaded, waiting to be processed",
  );
  const session = await sessionFromCookies(await page.context().cookies());
  const found = await request.get(
    `${supabaseUrl()}/rest/v1/papers?select=id&original_filename=eq.${name}`,
    { headers: asSession(session) },
  );
  const [{ id }] = (await found.json()) as { id: string }[];
  expect((await runWorker(id)).result).toBe("ready");
  // Leave the seed student's library as it was: other suites count what is in it.
  return async () => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await library(page)
      .getByRole("button", { name: `Delete ${name}` })
      .click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  };
}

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
      const tidy = await uploadAndProcess(page, request, name);

      await page.setViewportSize(viewport);
      const box = page.locator("#question");
      await box.fill(QUESTION);
      const turn = page.getByTestId("turn").first();
      await oneQuestionAtATime(async () => {
        await page.getByRole("button", { name: "Ask", exact: true }).click();
        await expect(turn).toHaveAttribute("data-status", "answered", { timeout: 60_000 });
      });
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
      // The page shown is the page the cited sentence is on. Which page is cited first is not
      // fixed: the test PDF's pages match the question's words equally, and tied ranks have no order.
      await expect(source.first()).toContainText(/page (\d+): Sentence \d+ on page \1\b/);
      await page.keyboard.press("Escape");
      await tidy();
    });
  }

  test("a reply in 【n】 brackets shows chips, and no bracket or raw tag at any moment", async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const name = `ask-lenticular-${crypto.randomUUID().slice(0, 8)}.pdf`;
    const tidy = await uploadAndProcess(page, request, name);

    // Keep every text the conversation ever showed, however briefly.
    await page.evaluate(() => {
      const seen: string[] = [];
      Object.assign(window, { seen });
      new MutationObserver(() => seen.push(document.body.innerText)).observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
      });
    });
    await page.locator("#question").fill("What does the lenticular passage say?");
    const reply = page.waitForResponse("**/api/v1/questions");
    const turn = page.getByTestId("turn").first();
    await oneQuestionAtATime(async () => {
      await page.getByRole("button", { name: "Ask", exact: true }).click();
      await expect(turn).toHaveAttribute("data-status", "answered", { timeout: 60_000 });
    });
    await expect(turn.locator("button[data-citation-chip]").first()).toBeVisible();
    await expect(turn.getByTestId("removed-note")).toHaveCount(0);
    // The reply carries a note, and under an answer it is not shown (D35).
    expect(await (await reply).text()).toContain('"not_covered":"the sample size"');
    await expect(turn.getByTestId("not-covered")).toHaveCount(0);

    const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen);
    // The draft really was on screen, several times, so the check below is not an empty one.
    expect(seen.filter((text) => text.includes("Draft, not checked yet")).length).toBeGreaterThan(
      3,
    );
    for (const text of seen) expect(text).not.toMatch(/[【】†]|NOT COVERED/);
    await tidy();
  });

  test("with no author or year, the chip names the paper and the references say so", async ({
    page,
  }) => {
    // A canned reply: the seed student's papers are shared between tests, this must not be.
    await page.route("**/api/v1/questions", (route) => route.fulfill(finalOnly(NO_AUTHOR_ANSWER)));
    await page.goto("/app");
    await page.locator("#question").fill(NO_AUTHOR_ANSWER.question);
    await page.getByRole("button", { name: "Ask", exact: true }).click();

    const turn = page.getByTestId("turn").first();
    const chip = turn.locator("button[data-citation-chip]");
    await expect(chip).toHaveText("Attention Is All You Need, p. 3");
    await expect(chip).toHaveAccessibleName("Source: Attention Is All You Need, p. 3");
    await expect(turn).toContainText("Missing: author, year.");

    await chip.click();
    const source = page.getByRole("complementary", { name: /Source/ });
    await expect(source).toContainText("Attention Is All You Need, page 3");
    await expect(source).not.toContainText("missing]");

    // A numbered chip shows only "[1, p. 3]", so its spoken name says which paper that is.
    await page.getByRole("button", { name: /^Citations:/ }).click();
    await page.getByRole("menuitemradio", { name: /IEEE/ }).click();
    await expect(chip).toHaveText("[1, p. 3]");
    await expect(chip).toHaveAccessibleName("Source: [1, p. 3], Attention Is All You Need");
  });

  test('a "can\'t find this" refusal shows the note about what is missing', async ({ page }) => {
    await page.route("**/api/v1/questions", (route) => route.fulfill(finalOnly(NOT_FOUND)));
    await page.goto("/app");
    await page.locator("#question").fill(NOT_FOUND.question);
    await page.getByRole("button", { name: "Ask", exact: true }).click();

    const turn = page.getByTestId("turn").first();
    await expect(turn).toHaveAttribute("data-status", "no_evidence");
    await expect(turn.getByTestId("not-covered")).toHaveText(
      `Not in the passages LitLens found: ${NOT_FOUND.not_covered}`,
    );
  });

  test("an empty question is not sent", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/app");
    await expect(page.getByRole("button", { name: "Ask", exact: true })).toBeDisabled();
  });

  test("@ names a ready paper, and the real API answers from it", async ({ page, request }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const name = `mention-${crypto.randomUUID().slice(0, 8)}.pdf`;
    const paper = await addPaper(page, request, name);
    await page.goto("/app");
    const box = page.locator("#question");
    const options = page.getByTestId("mention-picker").getByRole("option");
    // A student can make cards, so the Paper cards tab is there; gaps are not built yet.
    await expect(box).toBeVisible();
    await expect(page.getByRole("tab", { name: "Gaps", exact: true })).toHaveCount(0);
    await expect(library(page).getByText(name)).toBeVisible();

    await box.click();
    await box.pressSequentially(`@${name.slice(0, 16)}`);
    await expect(options).toHaveCount(1);
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("mention-chip")).toHaveCount(1);
    await box.pressSequentially("how does retrieval augmented generation work?");
    const sent = page.waitForRequest("**/api/v1/questions");
    const turn = page.getByTestId("turn").first();
    await oneQuestionAtATime(async () => {
      await page.getByRole("button", { name: "Ask", exact: true }).click();
      await expect(turn).toHaveAttribute("data-status", "answered", { timeout: 60_000 });
    });
    expect((await sent).postDataJSON()).toMatchObject({ paper_ids: [paper.id] });
    await expect(turn.locator("button[data-citation-chip]").first()).toBeVisible();
    await paper.remove();
  });
});
