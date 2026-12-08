import { expect, test } from "@playwright/test";
import type { SupabaseClient } from "@supabase/supabase-js";

import {
  DEMO_COLLECTION_ID,
  attributionFor,
  listDemoPapers,
  listSuggestedQuestions,
} from "../src/lib/demo/library";
import listed from "../src/lib/demo/papers.json";

/** A stand-in for the query builder that records the calls and answers with `result`. */
function client(result: { data: unknown; error: unknown }) {
  const calls: unknown[][] = [];
  const chain: Record<string, unknown> = {
    then: (resolve: (value: unknown) => void) => resolve(result),
  };
  for (const name of ["from", "select", "eq", "order"]) {
    chain[name] = (...args: unknown[]) => {
      calls.push([name, ...args]);
      return chain;
    };
  }
  return { calls, client: chain as unknown as SupabaseClient };
}

test("a listed paper links to its arXiv version and its licence; an unknown file to neither", () => {
  const [first] = listed;
  expect(attributionFor(`${first.arxiv_id}${first.version}.pdf`)).toEqual({
    arxivUrl: `https://arxiv.org/abs/${first.arxiv_id}${first.version}`,
    licenceUrl: "http://creativecommons.org/licenses/by/4.0/",
  });
  expect(attributionFor("mine.pdf")).toBeUndefined();
  expect(attributionFor(`${first.arxiv_id}v99.pdf`)).toBeUndefined();
});

test("only ready papers of the demo collection are listed, with their attribution", async () => {
  const [first] = listed;
  const row = {
    id: "p1",
    title: first.title,
    authors: [{ family: "Es", given: "S." }],
    year: 2023,
    page_count: 8,
    original_filename: `${first.arxiv_id}${first.version}.pdf`,
  };
  const fake = client({ data: [row], error: null });
  const [paper] = await listDemoPapers(fake.client);
  expect(paper).toMatchObject({ id: "p1", title: first.title, year: 2023, pageCount: 8 });
  expect(paper.attribution?.licenceUrl).toContain("licenses/by/4.0");
  expect(fake.calls).toContainEqual(["eq", "collection_id", DEMO_COLLECTION_ID]);
  expect(fake.calls).toContainEqual(["eq", "status", "ready"]);
});

test("suggested questions come in their published order", async () => {
  const fake = client({ data: [{ question: "One?" }, { question: "Two?" }], error: null });
  expect(await listSuggestedQuestions(fake.client)).toEqual(["One?", "Two?"]);
  expect(fake.calls).toContainEqual(["order", "position"]);
});

test("a failed read is an error, not an empty demo", async () => {
  const failed = () => client({ data: null, error: new Error("no") }).client;
  await expect(listDemoPapers(failed())).rejects.toThrow("no");
  await expect(listSuggestedQuestions(failed())).rejects.toThrow("no");
});
