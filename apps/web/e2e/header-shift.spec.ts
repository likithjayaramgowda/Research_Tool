import { expect, test } from "@playwright/test";

// The allowance text arrives after the page. The header must already have room for it, or on a
// phone it grows a row and everything below jumps (found on production, Lighthouse CLS 0.26).

test.describe(
  "the workspace header does not move when the allowance arrives",
  { tag: "@ci" },
  () => {
    for (const width of [320, 360, 390, 412]) {
      test(`at ${width}px`, async ({ page }) => {
        await page.setViewportSize({ width, height: 800 });
        // Hold the activity call back until the page has settled, to see the state before it.
        let release: () => void = () => {};
        const held = new Promise<void>((resolve) => (release = resolve));
        await page.route("**/rest/v1/rpc/record_usage", async (route) => {
          await held;
          await route.continue();
        });
        await page.addInitScript(() => sessionStorage.clear());
        await page.goto("/design/desk");
        const grid = page.locator("#conversation");
        await expect(grid).toBeVisible();
        const before = (await grid.boundingBox())!.y;
        await expect(page.getByTestId("allowance-pending")).toHaveCount(1);
        release();
        await expect(page.getByTestId("allowance")).toBeVisible();
        expect((await grid.boundingBox())!.y).toBe(before);
      });
    }
  },
);
