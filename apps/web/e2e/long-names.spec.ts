import { expect, test, type Locator, type Page } from "@playwright/test";
import path from "node:path";

import { THEMES, VIEWPORTS } from "./pages";
import { USER_STATE } from "./support/env";

// A 150-character file name with no spaces, everywhere a file name appears: the library card
// (two lines, an ellipsis, the whole name on hover and for screen readers), the delete dialog
// (wraps inside the box) and an upload error row. Nothing may push the page sideways.

const SHOTS = path.resolve(__dirname, "../../../docs/screenshots");
const LENGTH = 150;

/** `stem` repeated and cut to exactly LENGTH characters, ending ".pdf" (or `ext`). */
function longName(stem: string, ext = "pdf"): string {
  const tail = `.${ext}`;
  return (
    (stem.replaceAll(" ", "_") + "_Abcdefghij0123456789".repeat(10)).slice(
      0,
      LENGTH - tail.length,
    ) + tail
  );
}

const pdf = (name: string) => ({
  name,
  mimeType: "application/pdf",
  buffer: Buffer.concat([Buffer.from("%PDF-1.4\n"), Buffer.alloc(600 - 9, " ")]),
});

/** Is the element's box inside the container's box, on the left and right? */
async function within(inner: Locator, outer: Locator, what: string) {
  const [a, b] = [await inner.boundingBox(), await outer.boundingBox()];
  expect(a, `${what}: inner box`).not.toBeNull();
  expect(b, `${what}: outer box`).not.toBeNull();
  expect(a!.x, `${what}: starts inside`).toBeGreaterThanOrEqual(b!.x - 0.5);
  expect(a!.x + a!.width, `${what}: ends inside`).toBeLessThanOrEqual(b!.x + b!.width + 0.5);
}

/** The element's own content is not wider than the element (nothing is hidden or spilling). */
async function doesNotSpill(box: Locator, what: string) {
  const spill = await box.evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(spill, `${what}: content wider than its box by ${spill}px`).toBeLessThanOrEqual(1);
}

async function pageIsNotWiderThanScreen(page: Page) {
  const wider = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(wider, `the page scrolls sideways by ${wider}px`).toBeLessThanOrEqual(0);
}

test.describe.configure({ mode: "serial" });

for (const theme of THEMES) {
  for (const viewport of VIEWPORTS) {
    test(
      `a ${LENGTH}-character name fits ${theme} ${viewport.name}px`,
      { tag: "@ci" },
      async ({ browser }) => {
        test.setTimeout(90_000);
        const context = await browser.newContext({
          viewport: { width: viewport.width, height: viewport.height },
          colorScheme: theme,
          reducedMotion: "reduce",
          storageState: USER_STATE,
        });
        const page = await context.newPage();
        await page.goto("/app");
        const narrow = viewport.width < 1024;
        if (narrow) await page.getByRole("button", { name: "Library", exact: true }).click();
        const library = narrow
          ? page.getByRole("dialog", { name: "Library" })
          : page.getByRole("complementary", { name: "Library" });
        await expect(library.getByText("Opening your library")).toHaveCount(0);
        await expect(library.getByRole("button", { name: "Choose files" })).toBeEnabled();

        const tag = `${theme}${viewport.name}`;
        const name = longName(`Long_${tag}_${crypto.randomUUID().slice(0, 6)}`);
        expect(name).toHaveLength(LENGTH);
        const badName = longName(`Notes_${tag}`, "txt");

        // ── the library card ──
        await library.locator('input[type="file"]').setInputFiles(pdf(name));
        const row = library.getByTestId("library-paper").filter({ hasText: name.slice(0, 30) });
        await expect(row).toHaveCount(1);
        const label = row.getByTestId("file-name");
        await expect(label).toHaveAttribute("title", name);
        await expect(label).toHaveText(name); // all of it is in the page, for screen readers
        const lines = await label.evaluate((el) => {
          const style = getComputedStyle(el);
          return Math.round(el.getBoundingClientRect().height / parseFloat(style.lineHeight));
        });
        expect(lines, "the card shows at most two lines").toBeLessThanOrEqual(2);
        await within(label, row, "card name");
        await doesNotSpill(row, "library card");
        await expect(row.getByRole("button", { name: `Delete ${name}` })).toBeVisible();
        await within(row.getByRole("button", { name: `Delete ${name}` }), row, "delete button");

        // ── an upload error row ──
        await library.locator('input[type="file"]').setInputFiles({
          name: badName,
          mimeType: "text/plain",
          buffer: Buffer.from("not a pdf"),
        });
        const failed = library.getByTestId("upload").filter({ hasText: badName.slice(0, 30) });
        await expect(failed.getByRole("alert")).toBeVisible();
        await within(failed.getByTestId("file-name"), failed, "upload row name");
        await doesNotSpill(failed, "upload row");
        await pageIsNotWiderThanScreen(page);
        await page.screenshot({
          path: path.join(SHOTS, `long-name-library-${theme}-${viewport.name}.png`),
        });
        await failed.getByRole("button", { name: "Dismiss" }).click();

        // ── the delete dialog ──
        await row.getByRole("button", { name: `Delete ${name}` }).click();
        const dialog = page.getByRole("dialog", { name: "Delete this paper?" });
        await expect(dialog).toBeVisible();
        await within(dialog.getByTestId("file-name"), dialog, "dialog name");
        await doesNotSpill(dialog, "delete dialog");
        await within(dialog, page.locator("body"), "dialog on screen");
        await pageIsNotWiderThanScreen(page);
        await page.screenshot({
          path: path.join(SHOTS, `long-name-dialog-${theme}-${viewport.name}.png`),
        });
        await dialog.getByRole("button", { name: "Delete", exact: true }).click();
        await expect(dialog).toHaveCount(0);
        await expect(row).toHaveCount(0);
        await context.close();
      },
    );
  }
}
