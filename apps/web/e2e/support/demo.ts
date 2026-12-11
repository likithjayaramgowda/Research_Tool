/**
 * A fixed demo library for browser tests and screenshots: the real list of papers, real titles,
 * and one prepared answer whose text is invented for the test. It stands in for the database
 * reads only, so tests do not depend on, or change, what the shared local demo holds.
 */
import type { BrowserContext, Page } from "@playwright/test";

import { DEMO_COLLECTION_ID } from "../../src/lib/demo/library";
import listed from "../../src/lib/demo/papers.json";

// The first topic's papers: the list also holds the other topics' (D40).
const firstTopic = listed.filter(
  (entry) => ((entry as { topic?: string }).topic ?? "rag") === "rag",
);

export const DEMO_PAPERS = firstTopic.map((entry, index) => ({
  id: `p${index}`,
  title: entry.title,
  authors: [{ family: "Author", given: "A." }],
  year: 2000 + Number(entry.arxiv_id.slice(0, 2)),
  journal: null,
  volume: null,
  issue: null,
  page_range: null,
  doi: null,
  publisher: null,
  page_count: 10,
  arxiv_id: entry.arxiv_id,
  original_filename: `${entry.arxiv_id}${entry.version}.pdf`,
}));

export const SUGGESTED = [
  "How does SelfCheckGPT detect hallucinations without an external knowledge base?",
  "What are the seven failure points of a retrieval augmented generation system?",
  "What does the TRACe framework in RAGBench measure?",
];

export const PREPARED = {
  status: "answered",
  message: null,
  question: SUGGESTED[0],
  sentences: [{ id: "s1", text: "Test sentence from a prepared answer.", citations: ["c1"] }],
  sources: [
    {
      chunk_id: "c1",
      paper_id: "p0",
      page_start: 3,
      page_end: 3,
      section: "3 Method",
      text: "Test passage for the prepared answer.",
    },
  ],
  papers: [DEMO_PAPERS[0]],
  removed: 0,
  not_covered: null,
  remaining: null,
  precomputed: true,
  model: "test-model",
  prompt_version: "answer@4",
  usage: null,
  timing: {},
};

export const RAG_TOPIC = {
  id: DEMO_COLLECTION_ID,
  name: "RAG and LLM evaluation",
  slug: "rag",
};

/** Answer the demo's database reads (its topic, papers and questions) from the fixed data above. */
export async function mockDemoLibrary(target: Page | BrowserContext, questions = SUGGESTED) {
  await target.route("**/rest/v1/collections?*", (route) => route.fulfill({ json: [RAG_TOPIC] }));
  await target.route("**/rest/v1/papers?*", (route) => route.fulfill({ json: DEMO_PAPERS }));
  await target.route("**/rest/v1/demo_answers?*", (route) =>
    route.fulfill({ json: questions.map((question, i) => ({ question, position: i + 1 })) }),
  );
}
