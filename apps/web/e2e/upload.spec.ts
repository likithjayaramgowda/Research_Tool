import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { USER_STATE } from "./support/env";
import { asSession, sessionFromCookies, supabaseUrl } from "./support/supabase";

// The whole upload flow against a real local Supabase and the real API: slice 1.1. Seed user A
// stands in for a Google user. Every test uses its own file names, because they share the library.

const library = (page: Page) => page.getByRole("complementary", { name: "Library" });
const paper = (page: Page, name: string) =>
  library(page).getByTestId("library-paper").filter({ hasText: name });
const choose = (page: Page) => library(page).locator('input[type="file"]');

const unique = (stem: string) => `${stem}-${crypto.randomUUID().slice(0, 8)}.pdf`;
const pdf = (name: string, size = 600) => ({
  name,
  mimeType: "application/pdf",
  buffer: Buffer.concat([Buffer.from("%PDF-1.4\n"), Buffer.alloc(size - 9, " ")]),
});

async function openLibrary(page: Page) {
  await page.goto("/app");
  // The input works once React has taken over the page and the library has been read.
  await expect(library(page).getByText("Opening your library")).toHaveCount(0);
  await expect(library(page).getByRole("button", { name: "Choose files" })).toBeEnabled();
}

/** The database rows for a file name, asked as the signed-in user. */
async function rows(page: Page, request: APIRequestContext, name: string) {
  const session = await sessionFromCookies(await page.context().cookies());
  const response = await request.get(
    `${supabaseUrl()}/rest/v1/papers?select=id,status,storage_path&original_filename=eq.${name}`,
    { headers: asSession(session) },
  );
  expect(response.status()).toBe(200);
  return (await response.json()) as { id: string; status: string; storage_path: string }[];
}

async function stored(page: Page, request: APIRequestContext, path: string) {
  const session = await sessionFromCookies(await page.context().cookies());
  const response = await request.get(
    `${supabaseUrl()}/storage/v1/object/info/authenticated/papers/${path}`,
    { headers: asSession(session) },
  );
  return response.status() === 200;
}

async function deletePaper(page: Page, name: string) {
  await library(page)
    .getByRole("button", { name: `Delete ${name}` })
    .click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
  // The dialog closes only once the server has answered. Wait for that first: while it is open
  // the page behind it is hidden from role queries, so "no such paper" would pass at once.
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(paper(page, name)).toHaveCount(0);
}

test.describe("uploading to your own library", { tag: "@ci" }, () => {
  test.use({ storageState: USER_STATE, viewport: { width: 1280, height: 800 } });

  test("upload a PDF, see it, delete it after confirming, and it is gone", async ({
    page,
    request,
  }) => {
    const name = unique("study");
    await openLibrary(page);
    await choose(page).setInputFiles(pdf(name));
    await expect(paper(page, name)).toContainText("Uploaded, waiting to be processed");

    const [row] = await rows(page, request, name);
    expect(row.status).toBe("uploaded");
    expect(await stored(page, request, row.storage_path)).toBe(true);

    // It is still there after a reload: it comes from the database, not from this tab.
    await openLibrary(page);
    await expect(paper(page, name)).toBeVisible();

    // Cancelling keeps it.
    const bin = library(page).getByRole("button", { name: `Delete ${name}` });
    await bin.click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toContainText("Delete this paper?");
    await expect(dialog).toContainText("This can't be undone.");
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toHaveCount(0);
    expect(await rows(page, request, name)).toHaveLength(1);

    await deletePaper(page, name);
    expect(await rows(page, request, name)).toEqual([]);
    expect(await stored(page, request, row.storage_path)).toBe(false);
  });

  for (const refused of [
    {
      what: "a file that is not a PDF",
      file: { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") },
      says: "Only PDF files can be uploaded.",
    },
    {
      what: "a file over 20 MB",
      file: pdf("huge.pdf", 20 * 1024 * 1024 + 1),
      says: "This file is larger than 20 MB.",
    },
  ]) {
    test(`${refused.what} is refused, with the reason`, async ({ page, request }) => {
      const asked: string[] = [];
      page.on("request", (r) => {
        if (r.url().includes("/api/v1/uploads/intent")) asked.push(r.url());
      });
      await openLibrary(page);
      await choose(page).setInputFiles(refused.file);
      const upload = library(page).getByTestId("upload").filter({ hasText: refused.file.name });
      await expect(upload.getByRole("alert")).toHaveText(refused.says);
      expect(asked).toEqual([]);
      expect(await rows(page, request, refused.file.name)).toEqual([]);
      await upload.getByRole("button", { name: "Dismiss" }).click();
      await expect(upload).toHaveCount(0);
    });
  }

  test("the server's refusal is shown against the file", async ({ page }) => {
    await page.route("**/api/v1/uploads/intent", (route) =>
      route.fulfill({ status: 409, json: { detail: { code: "storage_limit_reached" } } }),
    );
    const name = unique("full");
    await openLibrary(page);
    await choose(page).setInputFiles(pdf(name));
    await expect(library(page).getByTestId("upload").filter({ hasText: name })).toContainText(
      "over 50 MB",
    );
  });

  test("a transfer that fails says so and leaves no paper behind", async ({ page, request }) => {
    await page.route("**/storage/v1/object/upload/sign/**", (route) =>
      route.request().method() === "PUT" ? route.abort() : route.continue(),
    );
    const name = unique("dropped-line");
    await openLibrary(page);
    await choose(page).setInputFiles(pdf(name));
    await expect(library(page).getByTestId("upload").filter({ hasText: name })).toContainText(
      "could not be sent",
    );
    await expect(paper(page, name)).toHaveCount(0);
    expect(await rows(page, request, name)).toEqual([]);
  });

  test("several files dropped at once all arrive; a failed delete keeps the paper", async ({
    page,
  }) => {
    const names = [unique("dropped-one"), unique("dropped-two")];
    await openLibrary(page);
    const data = await page.evaluateHandle((files) => {
      const transfer = new DataTransfer();
      for (const file of files) {
        transfer.items.add(new File(["%PDF-1.4 dropped"], file, { type: "application/pdf" }));
      }
      return transfer;
    }, names);
    await library(page).getByText("Drop PDF files here").dispatchEvent("drop", {
      dataTransfer: data,
    });
    for (const name of names) {
      await expect(paper(page, name)).toContainText("Uploaded, waiting to be processed");
    }

    await page.route("**/api/v1/papers/**", (route) =>
      route.fulfill({ status: 502, json: { detail: { code: "supabase_unavailable" } } }),
    );
    await library(page)
      .getByRole("button", { name: `Delete ${names[0]}` })
      .click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Delete", exact: true }).click();
    await expect(dialog.getByRole("alert")).toContainText("could not be reached");
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(paper(page, names[0])).toBeVisible();

    await page.unroute("**/api/v1/papers/**");
    for (const name of names) await deletePaper(page, name);
  });

  test("the demo is never a place to upload, even when signed in", async ({ page }) => {
    await page.goto("/demo");
    await expect(library(page).getByTestId("upload-elsewhere")).toBeVisible();
    await expect(library(page).getByRole("button", { name: "Choose files" })).toHaveCount(0);
    await expect(library(page).getByTestId("library-paper")).toHaveCount(0);
    await library(page).getByRole("link", { name: "Go to your library" }).click();
    await expect(page).toHaveURL(/\/app$/);
    // The shared demo papers never appear in someone's own library (D31).
    await expect(paper(page, "Demo paper")).toHaveCount(0);
  });

  test("the limits are stated on the screen", async ({ page }) => {
    await openLibrary(page);
    await expect(library(page)).toContainText(
      "PDFs only. Up to 30 papers and 50 MB in all, 20 MB per file.",
    );
    await expect(library(page)).toContainText(
      "Accounts inactive for 30 days lose their papers, questions and answers.",
    );
  });
});
