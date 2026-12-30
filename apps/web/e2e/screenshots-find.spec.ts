import { expect, test } from "@playwright/test";
import path from "node:path";

import { USER_STATE } from "./support/env";

// Screenshots of "Find papers" (D44): light and dark, wide and phone. The sources are not called:
// the answer is a recorded-shape one, so the pictures are the same every time.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");
const shot = (name: string) => path.join(SHOTS, `${name}.png`);

const base = {
  authors: ["Ann Author", "Bo Writer", "Cy Scholar"],
  year: 2023,
  venue: "A Journal of Retrieval",
  abstract:
    "We compare retrieval strategies for question answering over scientific papers and report which hold up when the question is hard.",
  doi: null,
  arxiv_id: null,
  in_topic: false,
  found_at: ["openalex"],
  check_licence: false,
};
const RESULTS = [
  {
    ...base,
    id: "openalex:W11",
    title: "Retrieval strategies for scientific question answering",
    source_link: "https://openalex.org/W11",
    can_add: true,
    licence: "cc-by",
  },
  {
    ...base,
    id: "openalex:W12",
    title: "A survey of retrieval-augmented generation",
    year: 2022,
    source_link: "https://openalex.org/W12",
    can_add: false,
    licence: null,
  },
  {
    ...base,
    id: "openalex:W13",
    title: "Already in your topic",
    source_link: "https://openalex.org/W13",
    in_topic: true,
    can_add: false,
    licence: "cc-by",
  },
];

for (const scheme of ["light", "dark"] as const) {
  for (const [width, height] of [
    [1280, 800],
    [390, 844],
  ] as const) {
    test.describe(`${scheme} ${width}`, () => {
      test.use({ storageState: USER_STATE, colorScheme: scheme, reducedMotion: "reduce" });
      test(`find papers results`, async ({ page }) => {
        await page.setViewportSize({ width, height });
        await page.route("**/api/v1/papers/search**", (route) =>
          route.fulfill({
            status: 200,
            json: {
              results: RESULTS,
              answered_by: "openalex",
              fell_back: false,
              cached: false,
              searches_left: 18,
            },
          }),
        );
        await page.goto("/app");
        if (width < 1024) {
          await page.getByRole("button", { name: "Library", exact: true }).click();
        }
        await page.getByTestId("find-papers-open").locator("visible=true").click();
        await page.getByTestId("find-input").fill("retrieval for scientific questions");
        await page.getByTestId("find-submit").click();
        await expect(page.getByTestId("find-result")).toHaveCount(3);
        await page.waitForTimeout(300);
        await page.screenshot({ path: shot(`find-papers-${scheme}-${width}`) });
      });
    });
  }
}
