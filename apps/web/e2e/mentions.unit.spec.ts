import { expect, test } from "@playwright/test";

import { askQuestion } from "../src/lib/questions/ask";
import { activeMention, insertName, matchingPapers } from "../src/lib/questions/mentions";
import { nothingRelevantNote, refusalMessage } from "../src/lib/questions/messages";

const at = (text: string) => activeMention(text, text.length);

test.describe("which @ is being typed", () => {
  test("at the start, after a space and after a bracket", () => {
    expect(at("@")).toEqual({ start: 0, query: "" });
    expect(at("@rag")).toEqual({ start: 0, query: "rag" });
    expect(at("compare @ARES")).toEqual({ start: 8, query: "ARES" });
    expect(at("compare (@ar")).toEqual({ start: 9, query: "ar" });
    expect(at("@Seven Failure")).toEqual({ start: 0, query: "Seven Failure" });
  });

  test("not in an email address, a new line, or after a space", () => {
    expect(at("write to me@uni.edu")).toBeNull();
    expect(at("@ then")).toBeNull();
    expect(at("@rag\nmore")).toBeNull();
    expect(at("no mention here")).toBeNull();
    expect(at(`@${"x".repeat(41)}`)).toBeNull();
  });

  test("only what is before the cursor counts", () => {
    expect(activeMention("@rag how?", 4)).toEqual({ start: 0, query: "rag" });
    expect(activeMention("@rag how?", 0)).toBeNull();
  });
});

const PAPERS = [
  { id: "1", title: "Ragas: Automated Evaluation of Retrieval Augmented Generation" },
  { id: "2", title: "ARES: An Automated Evaluation Framework" },
  { id: "3", title: "Dense X Retrieval" },
];

test("the list filters by any part of the title, whatever the case, without those chosen", () => {
  const ids = (query: string, chosen = [] as typeof PAPERS) =>
    matchingPapers(PAPERS, query, chosen).map((p) => p.id);
  expect(ids("")).toEqual(["1", "2", "3"]);
  expect(ids("AUTOMATED")).toEqual(["1", "2"]);
  expect(ids("dense x ")).toEqual(["3"]);
  expect(ids("automated", [PAPERS[0]])).toEqual(["2"]);
  expect(ids("zzz")).toEqual([]);
});

test.describe("choosing a paper", () => {
  test("puts its short name where the @ was, and the cursor after it", () => {
    expect(insertName("@rag", { start: 0, query: "rag" }, PAPERS[0].title)).toEqual({
      text: "Ragas ",
      caret: 6,
    });
  });

  test("keeps the rest of the sentence, with one space", () => {
    const text = "How does @ar differ?";
    expect(insertName(text, { start: 9, query: "ar" }, PAPERS[1].title)).toEqual({
      text: "How does ARES differ?",
      caret: 14,
    });
  });

  test("a long title is cut without an ellipsis in the question", () => {
    const long = "Seven Failure Points When Engineering a Retrieval Augmented Generation System";
    expect(insertName("@", { start: 0, query: "" }, long).text).toBe("Seven Failure Points When ");
  });
});

test.describe("asking with named papers", () => {
  const body = async (ids: string[]) => {
    let sent = "";
    const fetcher = ((_url: string, init: RequestInit) => {
      sent = String(init.body);
      return Promise.resolve(new Response("{}", { status: 422 }));
    }) as unknown as typeof fetch;
    const nothing = { onStart() {}, onDraft() {}, onFinal() {} };
    await askQuestion("t", "Q?", "demo", nothing, undefined, ids, fetcher).catch(() => {});
    return JSON.parse(sent) as unknown;
  };

  test("their ids go to the API", async () => {
    expect(await body(["a", "b"])).toEqual({
      question: "Q?",
      scope: "demo",
      paper_ids: ["a", "b"],
    });
  });

  test("with none, the request is exactly as before", async () => {
    expect(await body([])).toEqual({ question: "Q?", scope: "demo" });
  });
});

test("the refusals are readable, and a paper left out is named by its short title", () => {
  expect(refusalMessage("too_many_papers")).toContain("at most 5 papers");
  expect(refusalMessage("paper_not_ready")).toContain("isn't ready yet");
  expect(refusalMessage("paper_not_in_library")).toContain("not in this library");
  expect(nothingRelevantNote(PAPERS[0].title)).toBe("Nothing relevant found in Ragas");
  expect(nothingRelevantNote(null)).toBe("Nothing relevant found in one of the papers");
});
