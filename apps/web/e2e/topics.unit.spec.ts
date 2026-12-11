import { expect, test } from "@playwright/test";
import type { SupabaseClient } from "@supabase/supabase-js";
import { readFileSync } from "node:fs";
import path from "node:path";

import { listDemoPapers, listSuggestedQuestions } from "../src/lib/demo/library";
import { askQuestion } from "../src/lib/questions/ask";
import {
  MAX_TOPICS,
  MAX_TOPIC_NAME,
  TopicError,
  chooseTopic,
  cleanTopicName,
  createTopic,
  deleteTopic,
  listDemoTopics,
  listOwnTopics,
  renameTopic,
  topicMessage,
} from "../src/lib/topics";
import { uploadApi } from "../src/lib/uploads/api";

/** A stand-in for the query builder that records the calls and answers with `result`. */
function client(result: { data: unknown; error: unknown }) {
  const calls: unknown[][] = [];
  const chain: Record<string, unknown> = {
    then: (resolve: (value: unknown) => void) => resolve(result),
  };
  for (const name of ["from", "select", "eq", "order", "insert", "update", "delete", "single"]) {
    chain[name] = (...args: unknown[]) => {
      calls.push([name, ...args]);
      return chain;
    };
  }
  return { calls, client: chain as unknown as SupabaseClient };
}

const A = { id: "a", name: "My papers", slug: null };
const B = { id: "b", name: "Exoplanets", slug: "exoplanets" };

test("the limit of topics is the one the API and the database use", () => {
  const python = readFileSync(
    path.resolve(__dirname, "../../../packages/core/src/litlens_core/limits.py"),
    "utf8",
  );
  expect(Number(/^MAX_TOPICS = (\d+)/m.exec(python)?.[1])).toBe(MAX_TOPICS);
  expect(topicMessage("limit")).toContain(String(MAX_TOPICS));
  expect(topicMessage("failed")).not.toBe(topicMessage("limit"));
});

test("a name is trimmed, and refused if empty or longer than the database allows", () => {
  expect(cleanTopicName("  Sleep   and memory ")).toBe("Sleep and memory");
  expect(cleanTopicName("   ")).toBeNull();
  expect(cleanTopicName("x".repeat(MAX_TOPIC_NAME))).toHaveLength(MAX_TOPIC_NAME);
  expect(cleanTopicName("x".repeat(MAX_TOPIC_NAME + 1))).toBeNull();
  // An emoji is one character to Postgres, two to JavaScript's `length`.
  expect(cleanTopicName("🔭".repeat(MAX_TOPIC_NAME))).not.toBeNull();
});

test("a topic is chosen by id or slug, else the first", () => {
  expect(chooseTopic([A, B], "b")).toBe(B);
  expect(chooseTopic([A, B], "exoplanets")).toBe(B);
  expect(chooseTopic([A, B], "deleted")).toBe(A);
  expect(chooseTopic([A, B], null)).toBe(A);
  expect(chooseTopic([], "a")).toBeNull();
});

test("a student's list asks for their own only; the demo's for published ones in order", async () => {
  const own = client({ data: [{ id: "a", name: "My papers" }], error: null });
  expect(await listOwnTopics(own.client, "u1")).toEqual([A]);
  expect(own.calls).toContainEqual(["eq", "owner_id", "u1"]);

  const demo = client({ data: [B], error: null });
  expect(await listDemoTopics(demo.client)).toEqual([B]);
  expect(demo.calls).toContainEqual(["eq", "is_demo", true]);
  expect(demo.calls).toContainEqual(["eq", "published", true]);
  expect(demo.calls).toContainEqual(["order", "position"]);

  const broken = () => client({ data: null, error: new Error("no") }).client;
  await expect(listOwnTopics(broken(), "u1")).rejects.toThrow("no");
  await expect(listDemoTopics(broken())).rejects.toThrow("no");
});

test("creating sends only the owner and the name, and knows the limit refusal", async () => {
  const made = client({ data: { id: "a", name: "My papers" }, error: null });
  expect(await createTopic(made.client, "u1", "My papers")).toEqual(A);
  expect(made.calls).toContainEqual(["insert", { owner_id: "u1", name: "My papers" }]);

  const full = client({ data: null, error: { message: "topic_limit_reached" } });
  await expect(createTopic(full.client, "u1", "x")).rejects.toEqual(new TopicError("limit"));
  const other = client({ data: null, error: { message: "permission denied" } });
  await expect(createTopic(other.client, "u1", "x")).rejects.toMatchObject({ code: "failed" });
});

test("renaming changes only the name, and says so when nothing changed", async () => {
  const done = client({ data: [{ id: "a" }], error: null });
  await renameTopic(done.client, "a", "New");
  expect(done.calls).toContainEqual(["update", { name: "New" }]);
  expect(done.calls).toContainEqual(["eq", "id", "a"]);

  const gone = client({ data: [], error: null });
  await expect(renameTopic(gone.client, "a", "New")).rejects.toMatchObject({ code: "failed" });
  const refused = client({ data: null, error: { message: "no" } });
  await expect(renameTopic(refused.client, "a", "New")).rejects.toMatchObject({ code: "failed" });
});

test("deleting names one topic", async () => {
  const done = client({ data: null, error: null });
  await deleteTopic(done.client, "a");
  expect(done.calls).toContainEqual(["delete"]);
  expect(done.calls).toContainEqual(["eq", "id", "a"]);
  const refused = client({ data: null, error: { message: "no" } });
  await expect(deleteTopic(refused.client, "a")).rejects.toMatchObject({ code: "failed" });
});

test("the demo's papers and questions are read for the chosen topic", async () => {
  for (const list of [listDemoPapers, listSuggestedQuestions]) {
    const fake = client({ data: [], error: null });
    await list(fake.client, "topic-2");
    expect(fake.calls).toContainEqual(["eq", "collection_id", "topic-2"]);
  }
});

test("a question carries its topic", async () => {
  let sent: unknown;
  const fetcher = (async (_url: unknown, init?: RequestInit) => {
    sent = JSON.parse(String(init?.body));
    return new Response(null, { status: 500 });
  }) as typeof fetch;
  const handlers = { onStart() {}, onDraft() {}, onFinal() {} };
  const ask = (topic?: string) =>
    askQuestion("t", "Why?", "library", handlers, undefined, [], fetcher, topic).catch(() => {});
  await ask("topic-2");
  expect(sent).toEqual({ question: "Why?", scope: "library", topic_id: "topic-2" });
  await ask();
  expect(sent).toEqual({ question: "Why?", scope: "library" });
});

test("an upload says which topic it goes into", async () => {
  const bodies: unknown[] = [];
  const real = globalThis.fetch;
  globalThis.fetch = (async (_url: unknown, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)));
    return Response.json({ paper_id: "p", upload_url: "u" });
  }) as typeof fetch;
  try {
    const api = uploadApi(async () => "t");
    const file = { name: "a.pdf", size: 1, type: "application/pdf" };
    await api.intent({ ...file, topicId: "topic-2" });
    await api.intent(file);
  } finally {
    globalThis.fetch = real;
  }
  expect(bodies[0]).toMatchObject({ topic_id: "topic-2" });
  expect(bodies[1]).not.toHaveProperty("topic_id");
});
