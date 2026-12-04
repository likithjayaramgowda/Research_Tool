import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { USER_STATE } from "./support/env";
import { asSession, sessionFromCookies, supabaseUrl } from "./support/supabase";
import { runWorker, testPdf } from "./support/worker";

// A paper from upload to ready, with the real worker running against local Supabase (slice 1.4).

const library = (page: Page) => page.getByRole("complementary", { name: "Library" });
const row = (page: Page, text: string) =>
  library(page).getByTestId("library-paper").filter({ hasText: text });
const unique = (stem: string) => `${stem}-${crypto.randomUUID().slice(0, 8)}.pdf`;

async function upload(page: Page, request: APIRequestContext, kind: "normal" | "scanned") {
  const name = unique(kind);
  await page.goto("/app");
  await expect(library(page).getByText("Opening your library")).toHaveCount(0);
  await library(page).locator('input[type="file"]').setInputFiles(testPdf(kind, name));
  await expect(row(page, name)).toContainText("Uploaded, waiting to be processed");
  const session = await sessionFromCookies(await page.context().cookies());
  const response = await request.get(
    `${supabaseUrl()}/rest/v1/papers?select=id&original_filename=eq.${name}`,
    { headers: asSession(session) },
  );
  const [{ id }] = (await response.json()) as { id: string }[];
  return { name, id, session };
}

/** Records every status and percentage the row shows, however briefly. */
async function watchRow(page: Page, name: string) {
  await page.evaluate((fileName) => {
    const seen: string[] = [];
    (window as unknown as { seen: string[] }).seen = seen;
    const note = () => {
      for (const item of document.querySelectorAll('[data-testid="library-paper"]')) {
        if (!item.textContent?.includes(fileName)) continue;
        const bar = item.querySelector('[role="progressbar"]')?.getAttribute("aria-valuenow");
        const entry = `${item.getAttribute("data-status")} ${bar ?? "-"}`;
        if (seen.at(-1) !== entry) seen.push(entry);
      }
    };
    note();
    new MutationObserver(note).observe(document.body, {
      subtree: true,
      childList: true,
      attributes: true,
      characterData: true,
    });
  }, name);
  return () => page.evaluate(() => (window as unknown as { seen: string[] }).seen);
}

async function remove(page: Page, name: string) {
  await library(page)
    .getByRole("button", { name: `Delete ${name}` })
    .click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row(page, name)).toHaveCount(0);
}

test.describe("watching a paper being processed", { tag: "@ci" }, () => {
  test.use({ storageState: USER_STATE, viewport: { width: 1280, height: 800 } });
  test.setTimeout(150_000);

  test("upload, see the stages move without reloading, reach ready", async ({ page, request }) => {
    const { name, id } = await upload(page, request, "normal");
    const seen = await watchRow(page, name);
    // About a second per step: the whole run is far shorter than the library's ten-second
    // re-read, so seeing every stage means the changes were pushed.
    const worker = runWorker(id, 0.6);
    await expect(row(page, name)).toContainText("Ready", { timeout: 90_000 });
    expect((await worker).result).toBe("ready");

    const entries = await seen();
    const statuses = [...new Set(entries.map((entry) => entry.split(" ")[0]))];
    expect(statuses).toEqual(["uploaded", "parsing", "chunking", "embedding", "ready"]);
    const percentages = entries.map((entry) => Number(entry.split(" ")[1])).filter(Number.isFinite);
    expect(percentages.length).toBeGreaterThanOrEqual(4);
    expect(percentages).toEqual([...percentages].sort((a, b) => a - b));
    await expect(row(page, name).getByRole("progressbar")).toHaveCount(0);
    await remove(page, name);
  });

  test("a scanned PDF fails with the reason, and can be deleted", async ({ page, request }) => {
    const { name, id } = await upload(page, request, "scanned");
    expect(await runWorker(id)).toMatchObject({ result: "failed", reason: "no_text_layer" });
    await expect(row(page, name)).toContainText("This PDF has no selectable text.");
    await expect(row(page, name).getByRole("progressbar")).toHaveCount(0);
    await remove(page, name);
  });

  test("a paper deleted elsewhere while processing leaves the library", async ({
    page,
    request,
  }) => {
    const { name, id, session } = await upload(page, request, "normal");
    const worker = runWorker(id, 3);
    await expect(row(page, name).getByRole("progressbar")).toBeVisible({ timeout: 60_000 });
    // Another tab: straight to the API, so this page is told nothing by its own actions.
    const deleted = await request.delete(`/api/v1/papers/${id}`, {
      headers: { Authorization: `Bearer ${session.access_token}` },
    });
    expect(deleted.status()).toBe(200);
    await expect(row(page, name)).toHaveCount(0, { timeout: 20_000 });
    expect((await worker).result).toBe("gone");
  });

  test("a paper deleted from its own row while processing goes at once", async ({
    page,
    request,
  }) => {
    const { name, id } = await upload(page, request, "normal");
    const worker = runWorker(id, 3);
    await expect(row(page, name).getByRole("progressbar")).toBeVisible({ timeout: 60_000 });
    await remove(page, name);
    expect((await worker).result).toBe("gone");
  });
});
