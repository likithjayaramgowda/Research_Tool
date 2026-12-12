import AxeBuilder from "@axe-core/playwright";
import { type Browser, type Page, expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { NO_SESSION, PORT } from "./support/env";
import { asSession, newUserCookies, sessionFromCookies, supabaseUrl } from "./support/supabase";
import { runDeletions, testPdf } from "./support/worker";

// Delete my account and Download my data (slice 4.4), through the real database, API and worker.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");

async function newStudent(browser: Browser, options: Parameters<Browser["newContext"]>[0] = {}) {
  const context = await browser.newContext({
    baseURL: `http://localhost:${PORT}`,
    viewport: { width: 1280, height: 900 },
    storageState: { cookies: [], origins: [] },
    ...options,
  });
  const cookies = await newUserCookies();
  await context.addCookies(
    cookies.map((c) => ({ ...c, domain: "localhost", path: "/", sameSite: "Lax" as const })),
  );
  const page = await context.newPage();
  await page.goto("/app");
  const session = await sessionFromCookies(cookies);
  return { context, page, session };
}

const library = (page: Page) => page.getByRole("complementary", { name: "Library" });
const menu = (page: Page) => page.getByTestId("account-menu");
const dialog = (page: Page) => page.getByRole("dialog", { name: "Delete your account?" });

async function upload(page: Page, name: string) {
  await library(page).locator('input[type="file"]').setInputFiles(testPdf("normal", name));
  await expect(library(page).getByTestId("library-paper").filter({ hasText: name })).toContainText(
    "Uploaded, waiting to be processed",
  );
}

async function openDeletion(page: Page) {
  await menu(page).click();
  await page.getByRole("menuitem", { name: "Delete my account" }).click();
  await expect(dialog(page)).toBeVisible();
}

test.describe("a student's data", { tag: "@ci" }, () => {
  test("Download my data holds their topics, titles and saved questions, and nobody else's", async ({
    browser,
    request,
  }) => {
    const other = await newStudent(browser);
    const me = await newStudent(browser);
    for (const [student, word] of [
      [other, "theirs"],
      [me, "mine"],
    ] as const) {
      await upload(student.page, `${word}.pdf`);
      const headers = asSession(student.session);
      const [topic] = (await (
        await request.get(
          `${supabaseUrl()}/rest/v1/collections?select=id&owner_id=eq.${student.session.user.id}`,
          { headers },
        )
      ).json()) as { id: string }[];
      for (const row of [
        { role: "user", content: `question of ${word}` },
        { role: "assistant", content: `answer of ${word}`, model: "m", prompt_version: "p" },
      ]) {
        const saved = await request.post(`${supabaseUrl()}/rest/v1/messages`, {
          headers,
          data: { collection_id: topic.id, ...row },
        });
        expect(saved.status()).toBe(201);
      }
    }

    await menu(me.page).click();
    const [file] = await Promise.all([
      me.page.waitForEvent("download"),
      me.page.getByRole("menuitem", { name: "Download my data" }).click(),
    ]);
    expect(file.suggestedFilename()).toMatch(/^litlens-data-\d{4}-\d\d-\d\d\.json$/);
    const text = readFileSync(await file.path(), "utf8");
    const data = JSON.parse(text) as {
      topics: {
        name: string;
        papers: { file_name: string }[];
        saved_questions: { question: string; answer: string }[];
      }[];
    };
    expect(data.topics.map((t) => t.name)).toEqual(["My papers"]);
    expect(data.topics[0].papers.map((p) => p.file_name)).toEqual(["mine.pdf"]);
    expect(data.topics[0].saved_questions).toMatchObject([
      { question: "question of mine", answer: "answer of mine" },
    ]);
    expect(text).not.toContain("theirs");
    await other.context.close();
    await me.context.close();
  });

  test("deleting the account signs out and says it is gone, once the worker has done it", async ({
    browser,
    request,
  }) => {
    const me = await newStudent(browser);
    await upload(me.page, "going.pdf");
    // The tests have no Modal to wake: say it started, and run the worker here instead.
    await me.page.route("**/api/v1/account/delete", async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, json: { started: true } });
      expect(runDeletions().failed).toBe(0);
    });

    await openDeletion(me.page);
    const confirm = dialog(me.page).getByRole("button", { name: "Delete my account" });
    await expect(confirm).toBeDisabled();
    await dialog(me.page).getByRole("textbox").fill("delete");
    await expect(confirm).toBeDisabled();
    await dialog(me.page).getByRole("textbox").fill("delete my account");
    await confirm.click();

    await expect(me.page).toHaveURL(/\/account-deleted$/, { timeout: 90_000 });
    await expect(
      me.page.getByRole("heading", { name: "Your account and all your data are deleted" }),
    ).toBeVisible();
    // Signed out: the library sends them to sign in.
    await me.page.goto("/app");
    await expect(me.page).toHaveURL(/\/sign-in/);
    // And the account really is gone, not only forgotten by this browser.
    const gone = await request.get(`${supabaseUrl()}/auth/v1/user`, {
      headers: asSession(me.session),
    });
    expect(((await gone.json()) as { error_code?: string }).error_code).toBe("user_not_found");
    await me.context.close();
  });

  test("if the worker cannot start now, it says the deletion is on its way", async ({
    browser,
  }) => {
    const me = await newStudent(browser);
    await openDeletion(me.page);
    // By keyboard: type the words and press Enter.
    await dialog(me.page).getByRole("textbox").focus();
    await me.page.keyboard.type("delete my account");
    await me.page.keyboard.press("Enter");
    await expect(me.page).toHaveURL(/\/account-deleted\?state=queued$/);
    await expect(
      me.page.getByRole("heading", { name: "Your account is being deleted" }),
    ).toBeVisible();
    expect(runDeletions().failed).toBe(0);
    await me.context.close();
  });

  test("a failed request says so and keeps the student signed in", async ({ browser }) => {
    const me = await newStudent(browser);
    await me.page.route("**/api/v1/account/delete", (route) => route.fulfill({ status: 502 }));
    await openDeletion(me.page);
    await dialog(me.page).getByRole("textbox").fill("delete my account");
    await dialog(me.page).getByRole("button", { name: "Delete my account" }).click();
    await expect(dialog(me.page).getByRole("alert")).toContainText("That did not work");
    await dialog(me.page).getByRole("button", { name: "Cancel" }).click();
    await expect(dialog(me.page)).toHaveCount(0);
    await expect(menu(me.page)).toBeVisible();
    await me.context.close();
  });

  test("a demo session is offered neither", async ({ page }) => {
    await page.goto("/demo");
    await menu(page).click();
    await expect(page.getByRole("menuitem", { name: "Sign out" })).toBeVisible();
    await expect(page.getByRole("menuitem", { name: "Delete my account" })).toHaveCount(0);
    await expect(page.getByRole("menuitem", { name: "Download my data" })).toHaveCount(0);
  });

  for (const theme of THEMES) {
    for (const viewport of VIEWPORTS) {
      test(`the delete dialog ${theme} ${viewport.name}px`, async ({ browser }) => {
        const me = await newStudent(browser, {
          viewport: { width: viewport.width, height: viewport.height },
          colorScheme: theme,
          reducedMotion: "reduce",
        });
        await openDeletion(me.page);
        await me.page.evaluate(() => document.fonts.ready);
        await me.page.screenshot({
          path: path.join(SHOTS, `delete-account-${theme}-${viewport.name}.png`),
        });
        const results = await new AxeBuilder({ page: me.page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
          .analyze();
        expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
        await me.context.close();
      });
    }
  }
});

test.describe("how it works", { tag: "@ci" }, () => {
  test.use({ storageState: NO_SESSION });

  test("is linked from the home page and its header, and nothing on it moves", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("banner").getByRole("link", { name: "How it works" }).click();
    await expect(page).toHaveURL(/\/how-it-works$/);
    await expect(page.getByRole("heading", { level: 1, name: "How it works" })).toBeVisible();
    expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
    for (const step of ["Upload", "Chunks", "Hybrid search", "Early refusal", "Citation check"]) {
      await expect(page.getByRole("heading", { level: 3, name: step })).toBeVisible();
    }
    await expect(page.getByRole("link", { name: /full results/ })).toHaveAttribute(
      "href",
      /tree\/main\/evals\/results$/,
    );
    await page.goto("/");
    await page.getByRole("link", { name: /where it can go wrong/ }).click();
    await expect(page).toHaveURL(/\/how-it-works$/);
  });
});
