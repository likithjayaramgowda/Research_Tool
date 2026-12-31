import { expect, test, type Page } from "@playwright/test";

import { USER_STATE } from "./support/env";

// "Find papers" (D44) in the browser. The API's own answers are replaced here by recorded-shape
// answers (page.route), because the real sources are not called from tests; what is proven is
// what the student sees and what the browser sends. The server side is in api/tests and the
// database side in supabase/tests.

const OPEN = {
  id: "openalex:W11",
  title: "An open paper about retrieval",
  authors: ["Ann Author", "Bo Writer"],
  year: 2021,
  abstract: "We study retrieval for question answering.",
  venue: "A Journal",
  doi: "10.1/open",
  arxiv_id: null,
  source_link: "https://openalex.org/W11",
  in_topic: false,
  can_add: true,
  check_licence: false,
  licence: "cc-by",
  found_at: ["openalex"],
};
const CLOSED = {
  ...OPEN,
  id: "openalex:W12",
  title: "A closed paper",
  can_add: false,
  licence: null,
  source_link: "https://openalex.org/W12",
};
const ON_ARXIV = {
  ...OPEN,
  id: "openalex:W13",
  title: "A paper on arXiv",
  arxiv_id: "2001.00001",
  can_add: false,
  check_licence: true,
  licence: "cc-by",
  source_link: "https://openalex.org/W13",
};
const HELD = { ...OPEN, id: "openalex:W14", title: "Already here", in_topic: true };

const answer = (results: object[], extra: object = {}) => ({
  results,
  answered_by: "openalex",
  fell_back: false,
  cached: false,
  searches_left: 19,
  ...extra,
});

async function mockSearch(page: Page, body: object, status = 200) {
  await page.route("**/api/v1/papers/search**", (route) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) }),
  );
}

async function openFinder(page: Page, path: string) {
  await page.goto(path);
  await page.getByTestId("find-papers-open").click();
  await expect(page.getByRole("dialog", { name: "Find papers" })).toBeVisible();
}

async function search(page: Page, words = "retrieval") {
  await page.getByTestId("find-input").fill(words);
  await page.getByTestId("find-submit").click();
}

test.describe("finding papers, signed in", { tag: "@ci" }, () => {
  test.use({ storageState: USER_STATE, viewport: { width: 1280, height: 800 } });

  test("an open paper can be added; a closed one only opened at its source", async ({ page }) => {
    await mockSearch(page, answer([OPEN, CLOSED, HELD]));
    let sent: unknown = null;
    await page.route("**/api/v1/papers/add", (route) => {
      sent = route.request().postDataJSON();
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ paper_id: "p", status: "uploaded" }),
      });
    });
    await openFinder(page, "/app");
    await search(page);
    const cards = page.getByTestId("find-result");
    await expect(cards).toHaveCount(3);

    const open = cards.filter({ hasText: "An open paper about retrieval" });
    await expect(open.getByTestId("find-add")).toHaveText("Add to this topic");
    await expect(open.getByTestId("find-open-source")).toHaveAttribute(
      "href",
      "https://openalex.org/W11",
    );

    const closed = cards.filter({ hasText: "A closed paper" });
    await expect(closed.getByTestId("find-add")).toHaveCount(0);
    await expect(closed.getByTestId("find-cannot-add")).toContainText("download this one");
    await expect(closed.getByTestId("find-open-source")).toBeVisible();

    await expect(cards.filter({ hasText: "Already here" }).getByTestId("find-in-topic")).toHaveText(
      "Already in this topic",
    );
    await expect(page.getByTestId("find-attribution")).toHaveText("Results from OpenAlex.");

    await open.getByTestId("find-add").click();
    await expect(open.getByTestId("find-in-topic")).toContainText("Added");
    // Only the result's id (and the topic) goes to the server, never an address.
    expect(sent).toMatchObject({ result_id: "openalex:W11" });
    expect(Object.keys(sent as object).sort()).toEqual(["result_id", "topic_id"]);
  });

  test("a refused add says why, in the alert colour, and the button comes back", async ({
    page,
  }) => {
    await mockSearch(page, answer([OPEN]));
    await page.route("**/api/v1/papers/add", (route) =>
      route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ detail: { code: "paper_limit_reached", message: "x" } }),
      }),
    );
    await openFinder(page, "/app");
    await search(page);
    await page.getByTestId("find-add").click();
    await expect(page.getByRole("alert")).toContainText("already holds 30 papers");
    await expect(page.getByTestId("find-add")).toBeEnabled();
  });

  test("a paper on arXiv gets its button only after arXiv's own record allows it", async ({
    page,
  }) => {
    await mockSearch(
      page,
      answer([
        ON_ARXIV,
        { ...ON_ARXIV, id: "openalex:W15", arxiv_id: "2002.00002", title: "Second on arXiv" },
      ]),
    );
    await page.route("**/api/v1/papers/check-licence**", (route) => {
      const wanted = new URL(route.request().url()).searchParams.get("result");
      const yes = wanted === "arxiv:2001.00001";
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ can_add: yes, licence: yes ? "cc-by" : "arxiv-nonexclusive" }),
      });
    });
    await openFinder(page, "/app");
    await search(page);
    const first = page.getByTestId("find-result").filter({ hasText: "A paper on arXiv" });
    await expect(first.getByTestId("find-add")).toBeVisible();
    const second = page.getByTestId("find-result").filter({ hasText: "Second on arXiv" });
    await expect(second.getByTestId("find-add")).toHaveCount(0);
    await expect(second.getByTestId("find-cannot-add")).toBeVisible();
    await expect(second.getByTestId("find-open-source")).toBeVisible();
  });

  test("no results says so plainly, and it is not an error", async ({ page }) => {
    await mockSearch(page, answer([]));
    await openFinder(page, "/app");
    await search(page, "zzzz qqqq");
    await expect(page.getByTestId("find-empty")).toHaveText("No papers found. Try other words.");
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test("when every source is down it says that, and nothing else", async ({ page }) => {
    await mockSearch(page, { detail: { code: "sources_unavailable", message: "x" } }, 502);
    await openFinder(page, "/app");
    await search(page);
    await expect(page.getByTestId("find-failed")).toContainText("None of the paper sources");
    await expect(page.getByTestId("find-result")).toHaveCount(0);
  });

  test("an answer from the fallback says which source answered", async ({ page }) => {
    await mockSearch(
      page,
      answer(
        [{ ...CLOSED, found_at: ["arxiv"], source_link: "https://arxiv.org/abs/2002.00002" }],
        {
          answered_by: "arxiv",
          fell_back: true,
        },
      ),
    );
    await openFinder(page, "/app");
    await search(page);
    await expect(page.getByTestId("find-fell-back")).toContainText("from arXiv");
    await expect(page.getByTestId("find-attribution")).toContainText("Thank you to arXiv");
  });

  test("a spent allowance has its own sentence", async ({ page }) => {
    await mockSearch(page, { detail: { code: "searches_spent", message: "x" } }, 429);
    await openFinder(page, "/app");
    await search(page);
    await expect(page.getByTestId("find-failed")).toContainText("No paper searches are left");
  });

  test("the search words go to the server as a parameter, with the topic", async ({ page }) => {
    let url = "";
    await page.route("**/api/v1/papers/search**", (route) => {
      url = route.request().url();
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(answer([])),
      });
    });
    await openFinder(page, "/app");
    await search(page, "graph neural networks");
    await expect(page.getByTestId("find-empty")).toBeVisible();
    const parsed = new URL(url);
    expect(parsed.searchParams.get("q")).toBe("graph neural networks");
    expect(parsed.searchParams.get("topic")).toMatch(/^[0-9a-f-]{36}$/);
  });

  test('"Only papers I can add here" is on at first, and turning it off is sent', async ({
    page,
  }) => {
    const urls: string[] = [];
    await page.route("**/api/v1/papers/search**", (route) => {
      urls.push(route.request().url());
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(answer([])),
      });
    });
    await openFinder(page, "/app");
    await expect(page.getByTestId("find-only-open")).toBeChecked();
    await search(page);
    await expect(page.getByTestId("find-empty")).toBeVisible();
    await page.getByTestId("find-only-open").uncheck();
    await page.getByTestId("find-submit").click();
    await expect.poll(() => urls.length).toBe(2);
    expect(new URL(urls[0]).searchParams.get("only_open")).toBe("true");
    expect(new URL(urls[1]).searchParams.has("only_open")).toBe(false);
  });
});

test.describe("similar papers", { tag: "@ci" }, () => {
  test.use({ storageState: USER_STATE, viewport: { width: 1280, height: 800 } });

  const readyPaper = (page: Page) =>
    page.getByTestId("library-paper").and(page.locator('[data-status="ready"]')).first();

  test("a ready paper offers similar papers, found by OpenAlex, and they open or add like any", async ({
    page,
  }) => {
    await page.route("**/api/v1/papers/*/similar", (route) =>
      route.fulfill({ status: 200, json: answer([CLOSED]) }),
    );
    await page.goto("/app");
    await expect(readyPaper(page)).toBeVisible();
    await readyPaper(page).getByTestId("similar-papers-open").click();
    await expect(page.getByTestId("find-result")).toHaveCount(1);
    await expect(page.getByTestId("find-attribution")).toHaveText("Results from OpenAlex.");
    await expect(page.getByTestId("find-open-source")).toBeVisible();
  });

  test("a paper OpenAlex does not know says so, and its button is gone once that is closed", async ({
    page,
  }) => {
    await page.route("**/api/v1/papers/*/similar", (route) =>
      route.fulfill({
        status: 409,
        json: { detail: { code: "similar_unavailable", message: "x" } },
      }),
    );
    await page.goto("/app");
    await expect(readyPaper(page)).toBeVisible();
    const before = await page.getByTestId("similar-papers-open").count();
    await readyPaper(page).getByTestId("similar-papers-open").click();
    await expect(page.getByRole("dialog")).toContainText("not available for this paper");
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("similar-papers-open")).toHaveCount(before - 1);
  });
});

test.describe("finding papers in a demo session", { tag: "@ci" }, () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("it can search, but adding needs a Google account", async ({ page }) => {
    await mockSearch(page, answer([OPEN]));
    await openFinder(page, "/demo");
    await search(page);
    await expect(page.getByTestId("find-result")).toHaveCount(1);
    await expect(page.getByTestId("find-add")).toHaveCount(0);
    await expect(page.getByTestId("find-add-needs-account")).toContainText(
      "needs a Google account",
    );
    await expect(page.getByTestId("find-open-source")).toBeVisible();
  });
});
