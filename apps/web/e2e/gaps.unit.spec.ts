import { expect, test } from "@playwright/test";

import { gapsRefusal } from "../src/lib/gaps/messages";
import {
  findStatedGaps,
  gapsFromRow,
  ideaSetFrom,
  itemFrom,
  makeIdeas,
} from "../src/lib/gaps/read";
import { basedOnEarlierSet, withGaps } from "../src/lib/gaps/types";

const json = (status: number, body: unknown): typeof fetch =>
  (async () => new Response(JSON.stringify(body), { status })) as typeof fetch;

const item = { quote: "We leave this to future work.", label: "Left to future work", chunk: "c1" };

test("a stated gap needs a quote, a label and a passage", () => {
  expect(itemFrom({ ...item, page_start: 4 })?.page).toBe(4);
  expect(itemFrom(item)?.page).toBeNull();
  expect(itemFrom({ ...item, quote: "" })).toBeNull();
  expect(itemFrom({ ...item, label: undefined })).toBeNull();
  expect(itemFrom({ ...item, chunk: 1 })).toBeNull();
  expect(itemFrom(null)).toBeNull();
});

test("a saved row drops unusable items but keeps an empty result", () => {
  expect(gapsFromRow({ paper_id: "p", items: [item, { quote: "x" }] })?.items).toHaveLength(1);
  expect(gapsFromRow({ paper_id: "p", items: [] })?.items).toEqual([]);
  expect(gapsFromRow({ paper_id: "p" })).toBeNull();
  expect(gapsFromRow({ items: [] })).toBeNull();
});

test("ideas keep only those with at least one usable quote", () => {
  const quote = { paper_id: "p1", quote: "q", chunk: "c1" };
  const set = ideaSetFrom({
    paper_ids: ["p1", "p2", 3],
    ideas: [
      { idea: "A", why: "W", quotes: [quote, { nope: 1 }] },
      { idea: "B", why: "W", quotes: [] },
      { idea: "", why: "W", quotes: [quote] },
    ],
  });
  expect(set?.ideas.map((i) => i.idea)).toEqual(["A"]);
  expect(set?.ideas[0].quotes).toHaveLength(1);
  expect(set?.paperIds).toEqual(["p1", "p2"]);
  expect(ideaSetFrom({ ideas: [] })).toBeNull();
});

test("ideas are based on an earlier set when the ready papers changed", () => {
  const set = { ideas: [], paperIds: ["a", "b"] };
  expect(basedOnEarlierSet(set, ["b", "a"])).toBe(false);
  expect(basedOnEarlierSet(set, ["a"])).toBe(true);
  expect(basedOnEarlierSet(set, ["a", "c"])).toBe(true);
});

test("only papers with at least one stated gap count towards ideas", () => {
  const map = new Map([
    ["a", { paperId: "a", items: [] }],
    ["b", { paperId: "b", items: [{ quote: "q", label: "l", chunk: "c", page: null }] }],
  ]);
  expect(withGaps(map)).toBe(1);
});

test("finding gaps and making ideas read the API's replies and refusals", async () => {
  const got = await findStatedGaps("t", "p/1", json(200, { items: [item], remaining: 8 }));
  expect(got.gaps.items).toHaveLength(1);
  expect(got.remaining).toBe(8);
  await expect(findStatedGaps("t", "p", json(200, {}))).rejects.toMatchObject({
    code: "provider_unavailable",
  });
  await expect(
    makeIdeas("t", "x", json(409, { detail: { code: "not_enough_gaps" } })),
  ).rejects.toMatchObject({ code: "not_enough_gaps" });
  const none = await makeIdeas("t", "x", json(200, { ideas: [], remaining: 5, message: "None." }));
  expect(none.set).toBeNull();
  expect(none.message).toBe("None.");
  const some = await makeIdeas(
    "t",
    "x",
    json(200, {
      remaining: 5,
      paper_ids: ["a"],
      ideas: [{ idea: "I", why: "W", quotes: [{ paper_id: "a", quote: "q", chunk: "c" }] }],
    }),
  );
  expect(some.set?.ideas).toHaveLength(1);
});

test("refusals: own sentence first, shared sentence otherwise", () => {
  expect(gapsRefusal("not_enough_gaps")).toContain("at least 3");
  expect(gapsRefusal("not_signed_in")).toContain("Sign in");
});
