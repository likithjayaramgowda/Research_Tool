import { expect, test } from "@playwright/test";

import { relevanceRefusal, someNotChecked } from "../src/lib/relevance/messages";
import {
  TOPIC_TEXT_MAX,
  loadTopicText,
  saveTopicText,
  verdictFromRow,
} from "../src/lib/relevance/read";
import { PAPERS_PER_CALL, checkRelevance, replyFrom } from "../src/lib/relevance/run";
import { LABEL_WORDS, isStale, labelFromStored } from "../src/lib/relevance/types";
import { AskError } from "../src/lib/questions/ask";

const json = (status: number, body: unknown): typeof fetch =>
  (async () => new Response(JSON.stringify(body), { status })) as typeof fetch;

test("the stored third label is spelled with a hyphen, the page's with an underscore", () => {
  expect(labelFromStored("not-relevant")).toBe("not_relevant");
  expect(labelFromStored("not_relevant")).toBe("not_relevant");
  expect(labelFromStored("relevant")).toBe("relevant");
  expect(labelFromStored("partly")).toBe("partly");
  expect(labelFromStored("maybe")).toBeNull();
  expect(LABEL_WORDS.not_relevant).toBe("Not relevant");
});

test("a verdict is old when the topic text changed, spaces aside", () => {
  const v = { paperId: "p", label: "relevant" as const, reason: "r", citations: [], topic: "RAG" };
  expect(isStale(v, " RAG ")).toBe(false);
  expect(isStale(v, "RAG for law")).toBe(true);
  expect(isStale(v, "")).toBe(true);
});

test("a saved row without a label, reason or topic is not a verdict", () => {
  const row = { paper_id: "p", verdict: "partly", reason: "why", topic: "t", citations: ["c"] };
  expect(verdictFromRow(row)?.label).toBe("partly");
  expect(verdictFromRow({ ...row, verdict: "x" })).toBeNull();
  expect(verdictFromRow({ ...row, reason: 3 })).toBeNull();
  expect(verdictFromRow({ ...row, topic: undefined })).toBeNull();
  expect(verdictFromRow(null)).toBeNull();
});

test("replyFrom separates checked papers from those without a usable verdict", () => {
  const reply = replyFrom({
    remaining: 9,
    results: [
      { paper_id: "a", status: "checked", verdict: "not-relevant", reason: "r", topic: "t" },
      { paper_id: "b", status: "not_checked", problem: "wrong_paper" },
      { paper_id: "c", status: "checked", verdict: "bogus", reason: "r", topic: "t" },
    ],
  });
  expect(reply?.checked.map((c) => [c.paperId, c.label])).toEqual([["a", "not_relevant"]]);
  expect(reply?.notChecked).toEqual(["b", "c"]);
  expect(reply?.remaining).toBe(9);
  expect(replyFrom({ results: [] })).toBeNull();
  expect(replyFrom({ remaining: 1, results: [{}] })).toBeNull();
  expect(replyFrom("x")).toBeNull();
});

test("checkRelevance sends the paper ids and turns a refusal into its code", async () => {
  expect(PAPERS_PER_CALL).toBe(4);
  const seen: { url: string; body: string }[] = [];
  const ok = (async (url: string, init: RequestInit) => {
    seen.push({ url, body: String(init.body) });
    return new Response(JSON.stringify({ remaining: 3, results: [] }));
  }) as unknown as typeof fetch;
  const reply = await checkRelevance("tok", "t/1", ["a", "b"], ok);
  expect(reply.remaining).toBe(3);
  expect(seen[0].url).toBe("/api/v1/topics/t%2F1/relevance");
  expect(JSON.parse(seen[0].body)).toEqual({ paper_ids: ["a", "b"] });
  await expect(
    checkRelevance("tok", "t", ["a"], json(409, { detail: { code: "topic_text_empty" } })),
  ).rejects.toMatchObject({ code: "topic_text_empty" });
  await expect(checkRelevance("tok", "t", ["a"], json(200, { nope: 1 }))).rejects.toBeInstanceOf(
    AskError,
  );
  const down = (async () => {
    throw new Error("offline");
  }) as typeof fetch;
  await expect(checkRelevance("tok", "t", ["a"], down)).rejects.toMatchObject({ code: "network" });
});

test("the topic text is read, and saved trimmed, cut and cleared to null", async () => {
  const updates: unknown[] = [];
  const client = {
    from: () => ({
      select: () => ({ eq: async () => ({ data: [{ research_topic: "RAG" }], error: null }) }),
      update: (values: unknown) => ({
        eq: async () => (updates.push(values), { error: null }),
      }),
    }),
  } as never;
  expect(await loadTopicText(client, "t")).toBe("RAG");
  await saveTopicText(client, "t", `  ${"x".repeat(TOPIC_TEXT_MAX + 20)}  `);
  await saveTopicText(client, "t", "   ");
  expect(updates).toEqual([
    { research_topic: "x".repeat(TOPIC_TEXT_MAX) },
    { research_topic: null },
  ]);
  const failing = {
    from: () => ({ update: () => ({ eq: async () => ({ error: {} }) }) }),
  } as never;
  await expect(saveTopicText(failing, "t", "a")).rejects.toThrow();
});

test("refusals have their own sentences and fall back to the shared ones", () => {
  expect(relevanceRefusal("topic_text_empty")).toContain("researching");
  expect(relevanceRefusal("allowance_spent")).toContain("relevance checks");
  expect(relevanceRefusal("not_signed_in")).toContain("Sign in");
  expect(someNotChecked(1)).toContain("One paper");
  expect(someNotChecked(3)).toContain("3 papers");
});
