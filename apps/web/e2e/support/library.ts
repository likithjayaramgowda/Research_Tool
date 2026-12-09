/** A real paper in the seed student's library, processed by the real worker. */
import { type APIRequestContext, type Page, expect } from "@playwright/test";

import { asSession, sessionFromCookies, supabaseUrl } from "./supabase";
import { runWorker, testPdf } from "./worker";

export interface StoredChunk {
  chunk_id: string;
  paper_id: string;
  page_start: number;
  page_end: number;
  section: string | null;
  text: string;
}

const library = (page: Page) => page.getByRole("complementary", { name: "Library" });

/** Uploads and processes one test paper from a wide /app. */
export async function addPaper(page: Page, request: APIRequestContext, name: string) {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/app");
  await expect(library(page).getByText("Opening your library")).toHaveCount(0);
  await library(page).locator('input[type="file"]').setInputFiles(testPdf("normal", name));
  await expect(library(page).getByTestId("library-paper").filter({ hasText: name })).toContainText(
    "Uploaded, waiting to be processed",
  );
  const session = await sessionFromCookies(await page.context().cookies());
  const read = async <T>(query: string): Promise<T> =>
    (await (
      await request.get(`${supabaseUrl()}/rest/v1/${query}`, { headers: asSession(session) })
    ).json()) as T;
  const [{ id }] = await read<{ id: string }[]>(`papers?select=id&original_filename=eq.${name}`);
  expect((await runWorker(id)).result).toBe("ready");
  const chunks = await read<StoredChunk[]>(
    `chunks?select=chunk_id:id,paper_id,page_start,page_end,section,text&paper_id=eq.${id}&order=ordinal`,
  );
  return {
    id,
    chunks,
    /** Leaves the library as it was: other suites count what is in it. */
    async remove() {
      await page.setViewportSize({ width: 1280, height: 800 });
      await page.goto("/app");
      await library(page)
        .getByRole("button", { name: `Delete ${name}` })
        .click();
      await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
      await expect(page.getByRole("dialog")).toHaveCount(0);
    },
  };
}

/** A canned answer citing these stored passages, so the page a chip leads to is known. */
export function answerCiting(sources: StoredChunk[]) {
  return {
    status: "answered",
    message: null,
    question: "How is retrieval augmented generation evaluated?",
    sentences: sources.map((source, i) => ({
      id: `s${i + 1}`,
      text: `Test sentence ${i + 1} about the evaluation.`,
      citations: [source.chunk_id],
    })),
    sources,
    papers: [
      {
        id: sources[0].paper_id,
        title: "A Small Study of Retrieval Evaluation",
        authors: [{ family: "Doe", given: "Jane" }],
        year: 2024,
        journal: null,
        volume: null,
        issue: null,
        page_range: null,
        doi: null,
        publisher: null,
        page_count: 3,
      },
    ],
    removed: 0,
    not_covered: null,
    remaining: 9,
    model: null,
    prompt_version: null,
    usage: null,
    timing: {},
  };
}
