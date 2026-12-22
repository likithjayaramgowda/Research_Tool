import AxeBuilder from "@axe-core/playwright";
import { type Browser, type Page, expect, test } from "@playwright/test";
import path from "node:path";

import { finalOnly } from "./support/answers";
import { DEMO_PAPERS, PREPARED, RAG_TOPIC, SUGGESTED, mockDemoLibrary } from "./support/demo";
import { PORT } from "./support/env";
import { THEMES, VIEWPORTS } from "./pages";
import { asSession, newUserCookies, sessionFromCookies, supabaseUrl } from "./support/supabase";
import { NEUTRAL_EXAMPLE, TOPIC_EXAMPLES } from "../src/lib/demo/examples";
import { runWorker, testPdf } from "./support/worker";

// Topics (D40): a student's own, through the real database and API; the demo's, with its reads
// mocked, because only one demo topic exists until the others are published.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");

const library = (page: Page) => page.getByRole("complementary", { name: "Library" });
const inHeader = (page: Page) => page.getByRole("banner").getByRole("combobox", { name: "Topic" });
const inLibrary = (page: Page) => library(page).getByRole("combobox", { name: "Topic" });
const chosen = (page: Page) => inLibrary(page).locator("option:checked");
const row = (page: Page, name: string) =>
  library(page).getByTestId("library-paper").filter({ hasText: name });

async function violations(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`);
}

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

/** A new student's library, in a context of its own. */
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
  return { context, page };
}

/** Makes a topic using only the keyboard. */
async function newTopic(page: Page, name: string) {
  await library(page).getByRole("button", { name: "New topic" }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "New topic" });
  await dialog.getByRole("textbox", { name: "Topic name" }).focus();
  await page.keyboard.type(name);
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(chosen(page)).toHaveText(name);
}

test.describe("a student's topics", { tag: "@ci" }, () => {
  test("every one of a student's topics shows the neutral example", async ({ browser }) => {
    const { context, page } = await newStudent(browser);
    const example = page.locator("#question");
    await expect(example).toHaveAttribute("placeholder", NEUTRAL_EXAMPLE);
    await newTopic(page, "Sleep");
    await expect(example).toHaveAttribute("placeholder", NEUTRAL_EXAMPLE);
    await inLibrary(page).selectOption({ label: "My papers" });
    await expect(chosen(page)).toHaveText("My papers");
    await expect(example).toHaveAttribute("placeholder", NEUTRAL_EXAMPLE);
    // None of the demo topics' examples is ever offered here.
    for (const demoExample of Object.values(TOPIC_EXAMPLES)) {
      await expect(example).not.toHaveAttribute("placeholder", demoExample);
    }
    await context.close();
  });

  test("starts with My papers; made, switched, renamed and deleted", async ({
    browser,
    request,
  }) => {
    const { context, page } = await newStudent(browser);
    await expect(chosen(page)).toHaveText("My papers");
    await expect(inHeader(page)).toBeVisible();
    // The last topic cannot be deleted.
    await expect(library(page).getByRole("button", { name: "Delete topic" })).toHaveCount(0);

    await newTopic(page, "Sleep");
    await expect(library(page).getByTestId("empty-topic")).toContainText(
      "No papers in this topic yet.",
    );
    await expect(page.getByText("This topic has no papers yet.")).toBeVisible();

    // An upload goes into the chosen topic, and is processed by the real worker.
    const name = "In the sleep topic.pdf";
    await library(page).locator('input[type="file"]').setInputFiles(testPdf("normal", name));
    await expect(row(page, name)).toContainText("Uploaded, waiting to be processed");
    const session = await sessionFromCookies(await context.cookies());
    const read = async <T>(query: string): Promise<T> =>
      (await (
        await request.get(`${supabaseUrl()}/rest/v1/${query}`, { headers: asSession(session) })
      ).json()) as T;
    const [paper] = await read<{ id: string; collections: { name: string } }[]>(
      `papers?select=id,collections(name)&original_filename=eq.${encodeURIComponent(name)}`,
    );
    expect(paper.collections.name).toBe("Sleep");
    expect((await runWorker(paper.id)).result).toBe("ready");
    await page.reload();
    // The choice is remembered in this browser.
    await expect(chosen(page)).toHaveText("Sleep");
    await expect(row(page, name)).toBeVisible();

    // Switching by keyboard, from the header: the other topic has no such paper to see,
    // mention or ask about.
    await inHeader(page).focus();
    await page.keyboard.press("ArrowUp");
    await expect(chosen(page)).toHaveText("My papers");
    await expect(row(page, name)).toHaveCount(0);
    await expect(library(page).getByTestId("empty-topic")).toBeVisible();
    await expect(page.getByText("This topic has no papers yet.")).toBeVisible();

    await inLibrary(page).selectOption({ label: "Sleep" });
    await page.locator("#question").pressSequentially("@");
    await expect(page.getByTestId("mention-picker").getByRole("option")).toHaveCount(1);
    await page.keyboard.press("Escape");
    await page.locator("#question").fill("How is retrieval augmented generation evaluated?");
    const sent = page.waitForRequest("**/api/v1/questions");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    const [mine] = await read<{ id: string }[]>("collections?select=id&name=eq.Sleep");
    expect((await sent).postDataJSON()).toMatchObject({ scope: "library", topic_id: mine.id });
    await expect(page.getByTestId("turn")).toHaveCount(1);

    // A conversation belongs to its topic.
    await inLibrary(page).selectOption({ label: "My papers" });
    await expect(page.getByTestId("turn")).toHaveCount(0);

    await inLibrary(page).selectOption({ label: "Sleep" });
    await library(page).getByRole("button", { name: "Rename topic" }).click();
    const rename = page.getByRole("dialog", { name: "Rename topic" });
    await expect(rename.getByRole("textbox", { name: "Topic name" })).toHaveValue("Sleep");
    await rename.getByRole("textbox", { name: "Topic name" }).fill("Sleep and memory");
    await rename.getByRole("button", { name: "Save" }).click();
    await expect(chosen(page)).toHaveText("Sleep and memory");
    await expect(inHeader(page).locator("option:checked")).toHaveText("Sleep and memory");

    // With a paper in it, deleting asks first, and Cancel keeps everything.
    await library(page).getByRole("button", { name: "Delete topic" }).click();
    const question = page.getByRole("dialog", {
      name: "Delete 'Sleep and memory' and its 1 paper?",
    });
    await expect(question).toBeVisible();
    await question.getByRole("button", { name: "Cancel" }).click();
    await expect(row(page, name)).toBeVisible();
    await library(page).getByRole("button", { name: "Delete topic" }).click();
    await question.getByRole("button", { name: "Delete topic" }).click();
    await expect(question).toHaveCount(0);
    await expect(chosen(page)).toHaveText("My papers");
    await expect(inLibrary(page).locator("option")).toHaveCount(1);
    expect(await read<unknown[]>(`papers?select=id&id=eq.${paper.id}`)).toEqual([]);

    // An empty one goes at once.
    await newTopic(page, "Nothing in it");
    await library(page).getByRole("button", { name: "Delete topic" }).click();
    await expect(inLibrary(page).locator("option")).toHaveCount(1);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await context.close();
  });

  test("at ten topics, New topic is off and says why", async ({ browser, request }) => {
    const { context, page } = await newStudent(browser);
    await expect(chosen(page)).toHaveText("My papers");
    const session = await sessionFromCookies(await context.cookies());
    const add = (name: string) =>
      request.post(`${supabaseUrl()}/rest/v1/collections`, {
        headers: asSession(session),
        data: { owner_id: session.user.id, name },
      });
    for (let i = 2; i <= 9; i++) expect((await add(`Topic ${i}`)).status()).toBe(201);
    await page.reload();
    await expect(inLibrary(page).locator("option")).toHaveCount(9);
    // The tenth is made elsewhere while this tab is open: the database refuses an eleventh.
    await library(page).getByRole("button", { name: "New topic" }).click();
    expect((await add("Topic 10")).status()).toBe(201);
    const dialog = page.getByRole("dialog", { name: "New topic" });
    await dialog.getByRole("textbox", { name: "Topic name" }).fill("Eleventh");
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(dialog.getByRole("alert")).toContainText("You have 10 topics");
    await page.reload();
    await expect(inLibrary(page).locator("option")).toHaveCount(10);
    await expect(library(page).getByRole("button", { name: "New topic" })).toBeDisabled();
    await expect(library(page)).toContainText("You have 10 topics");
    await context.close();
  });

  for (const theme of THEMES) {
    for (const viewport of VIEWPORTS) {
      test(`screenshots and axe ${theme} ${viewport.name}px`, async ({ browser }) => {
        const { context, page } = await newStudent(browser, {
          viewport: { width: viewport.width, height: viewport.height },
          colorScheme: theme,
          reducedMotion: "reduce",
        });
        const narrow = viewport.width < 1024;
        const pane = narrow ? page.getByRole("dialog", { name: "Library" }) : library(page);
        const open = async () => {
          if (narrow) await page.getByRole("button", { name: "Library", exact: true }).click();
        };
        const shot = async (what: string) => {
          await page.evaluate(() => document.fonts.ready);
          await page.waitForTimeout(300);
          await page.screenshot({
            path: path.join(SHOTS, `${what}-${theme}-${viewport.name}.png`),
          });
          expect(await violations(page)).toEqual([]);
          expect(await overflow(page)).toBe(0);
        };
        await expect(inHeader(page)).toBeVisible();
        await open();
        await pane.getByRole("button", { name: "New topic" }).click();
        const dialog = page.getByRole("dialog", { name: "New topic" });
        await dialog.getByRole("textbox", { name: "Topic name" }).fill("Exoplanet atmospheres");
        await shot("topic-new");
        await dialog.getByRole("button", { name: "Create" }).click();
        await expect(pane.getByTestId("empty-topic")).toBeVisible();
        await shot("topic-empty");
        await pane
          .locator('input[type="file"]')
          .setInputFiles([
            testPdf("normal", "Water vapour on a hot Jupiter.pdf"),
            testPdf("normal", "Clouds on a warm Neptune.pdf"),
          ]);
        await expect(pane.getByTestId("library-paper")).toHaveCount(2);
        await expect(pane.getByTestId("library-paper").last()).toContainText(
          "waiting to be processed",
        );
        await pane.getByRole("button", { name: "Delete topic" }).click();
        await expect(
          page.getByRole("dialog", { name: "Delete 'Exoplanet atmospheres' and its 2 papers?" }),
        ).toBeVisible();
        await shot("topic-delete");
        await page
          .getByRole("dialog", { name: "Delete 'Exoplanet atmospheres' and its 2 papers?" })
          .getByRole("button", { name: "Delete topic" })
          .click();
        await expect(
          page.getByRole("dialog", { name: "Delete 'Exoplanet atmospheres' and its 2 papers?" }),
        ).toHaveCount(0);
        await context.close();
      });
    }
  }
});

const SECOND = { id: "00000000-0000-0000-0000-00000000e2e0", name: "Remote work", slug: "remote" };

/** The demo with two topics, each with its own papers and questions. */
async function twoTopics(page: Page, other: typeof SECOND = SECOND) {
  await mockDemoLibrary(page);
  await page.route("**/rest/v1/collections?*", (route) =>
    route.fulfill({ json: [RAG_TOPIC, other] }),
  );
  const isOther = (url: string) => url.includes(other.id);
  await page.route("**/rest/v1/papers?*", (route) =>
    route.fulfill({
      json: isOther(route.request().url()) ? DEMO_PAPERS.slice(0, 2) : DEMO_PAPERS,
    }),
  );
  await page.route("**/rest/v1/demo_answers?*", (route) =>
    route.fulfill({
      json: (isOther(route.request().url())
        ? ["Does working from home change output?"]
        : SUGGESTED
      ).map((question, i) => ({ question, position: i + 1 })),
    }),
  );
}

test.describe("the demo's topics", { tag: "@ci" }, () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("switching changes the papers, the questions, the address and what is asked", async ({
    page,
  }) => {
    await twoTopics(page);
    const asked: unknown[] = [];
    await page.route("**/api/v1/questions", (route) => {
      asked.push(route.request().postDataJSON());
      return route.fulfill(finalOnly(PREPARED));
    });
    await page.goto("/demo");
    await expect(page.getByTestId("demo-paper")).toHaveCount(DEMO_PAPERS.length);
    await page.getByRole("button", { name: SUGGESTED[0] }).click();
    await expect(page.getByTestId("turn")).toHaveCount(1);
    // Nobody can change the demo.
    await expect(page.getByRole("button", { name: "New topic" })).toHaveCount(0);

    await inHeader(page).focus();
    await page.keyboard.press("ArrowDown");
    await expect(chosen(page)).toHaveText(SECOND.name);
    await expect(page).toHaveURL(/\/demo\?topic=remote$/);
    await expect(page.getByTestId("demo-paper")).toHaveCount(2);
    await expect(page.getByTestId("turn")).toHaveCount(0);
    await page.getByRole("button", { name: "Does working from home change output?" }).click();
    await expect(page.getByTestId("turn")).toHaveCount(1);
    expect(asked.at(-1)).toEqual({
      question: "Does working from home change output?",
      scope: "demo",
      topic_id: SECOND.id,
    });

    await inLibrary(page).selectOption({ label: RAG_TOPIC.name });
    await expect(page).toHaveURL(/\/demo$/);
    await expect(page.getByTestId("demo-paper")).toHaveCount(DEMO_PAPERS.length);
  });

  test("the example in the question box follows the topic", async ({ page }) => {
    const exoplanets = { ...SECOND, name: "Exoplanet atmospheres", slug: "exoplanets" };
    const example = page.locator("#question");
    await twoTopics(page, exoplanets);
    await page.goto("/demo");
    await expect(example).toHaveAttribute("placeholder", TOPIC_EXAMPLES.rag);

    await inLibrary(page).selectOption({ label: exoplanets.name });
    await expect(example).toHaveAttribute("placeholder", TOPIC_EXAMPLES.exoplanets);

    await inLibrary(page).selectOption({ label: RAG_TOPIC.name });
    await expect(example).toHaveAttribute("placeholder", TOPIC_EXAMPLES.rag);

    // A link straight to a topic shows that topic's example, never the first one's.
    await page.goto("/demo?topic=exoplanets");
    await expect(chosen(page)).toHaveText(exoplanets.name);
    await expect(example).toHaveAttribute("placeholder", TOPIC_EXAMPLES.exoplanets);
  });

  test("a demo topic without an example of its own gets the neutral one", async ({ page }) => {
    await twoTopics(page); // SECOND's slug is "remote", which has none
    await page.goto("/demo?topic=remote");
    await expect(chosen(page)).toHaveText(SECOND.name);
    await expect(page.locator("#question")).toHaveAttribute("placeholder", NEUTRAL_EXAMPLE);
  });

  test("a link to a topic opens it", async ({ page }) => {
    await twoTopics(page);
    await page.goto("/demo?topic=remote");
    await expect(chosen(page)).toHaveText(SECOND.name);
    await expect(page.getByTestId("demo-paper")).toHaveCount(2);
  });

  test("with one topic there is nothing to switch", async ({ page }) => {
    await mockDemoLibrary(page);
    await page.goto("/demo");
    await expect(page.getByTestId("suggested-question").first()).toBeVisible();
    await expect(page.getByRole("combobox", { name: "Topic" })).toHaveCount(0);
  });

  for (const theme of THEMES) {
    for (const viewport of VIEWPORTS) {
      test(`screenshot and axe, switcher ${theme} ${viewport.name}px`, async ({ page }) => {
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await twoTopics(page);
        await page.goto("/demo");
        await expect(page.getByTestId("suggested-question").first()).toBeVisible();
        await expect(inHeader(page)).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({
          path: path.join(SHOTS, `demo-topics-${theme}-${viewport.name}.png`),
          animations: "disabled",
        });
        expect(await violations(page)).toEqual([]);
        expect(await overflow(page)).toBe(0);
      });
    }
  }
});
