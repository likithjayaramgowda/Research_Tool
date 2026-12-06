import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { nextReadDelay, oneAtATime, watchPapers } from "../src/lib/uploads/live";
import {
  failureReason,
  isBeingProcessed,
  isUnsettled,
  knownFailureCodes,
  PAUSED_TEXT,
  STATUS_TEXT,
} from "../src/lib/uploads/processing";

const read = (file: string) => readFileSync(path.resolve(__dirname, "../../..", file), "utf8");

test("every reason the worker can give has its own sentence, and no other", () => {
  const source = read("worker/litlens_worker/errors.py");
  const list = /Reason = Literal\[([^\]]+)\]/.exec(source)?.[1] ?? "";
  const codes = [...list.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
  expect(codes.length).toBeGreaterThanOrEqual(8);
  expect(knownFailureCodes().sort()).toEqual(codes.sort());
  for (const code of codes) expect(failureReason(code)).not.toBe(STATUS_TEXT.failed);
});

test("an unknown or missing reason still gets a plain sentence", () => {
  for (const code of [null, "", "something_new", "toString"]) {
    expect(failureReason(code)).toBe(STATUS_TEXT.failed);
  }
});

test("every status the database allows has words", () => {
  const migration = read("supabase/migrations/20261204150000_processing.sql");
  const list = /check \(\s*status in \(([^)]+)\)/.exec(migration)?.[1] ?? "";
  const statuses = [...list.matchAll(/'([a-z]+)'/g)].map((m) => m[1]);
  expect(statuses.sort()).toEqual(Object.keys(STATUS_TEXT).sort());
});

test("which papers show a bar, and which are still worth reading again", () => {
  const all = Object.keys(STATUS_TEXT) as (keyof typeof STATUS_TEXT)[];
  expect(all.filter(isBeingProcessed)).toEqual(["reading", "parsing", "chunking", "embedding"]);
  expect(all.filter(isUnsettled)).toEqual([
    "uploaded",
    "reading",
    "parsing",
    "chunking",
    "embedding",
  ]);
});

test("a burst of events becomes one read now and one after", async () => {
  let reads = 0;
  const gates: (() => void)[] = [];
  const run = oneAtATime(() => {
    reads += 1;
    return new Promise<void>((open) => gates.push(open));
  });
  const first = run();
  void run();
  void run();
  expect(reads).toBe(1);
  gates[0]();
  await expect.poll(() => reads).toBe(2);
  gates[1]();
  await first;
  expect(reads).toBe(2);
  void run(); // and it starts afresh afterwards
  expect(reads).toBe(3);
});

function fakeRealtime() {
  const seen: string[] = [];
  let event: () => void = () => {};
  let status: (value: string) => void = () => {};
  const channel = {
    on(_kind: string, filter: { table: string }, handler: () => void) {
      seen.push(`on ${filter.table}`);
      event = handler;
      return channel;
    },
    subscribe(handler: (value: string) => void) {
      seen.push("subscribe");
      status = handler;
    },
  };
  const client = {
    channel: () => channel,
    realtime: { setAuth: async () => void seen.push("auth") },
    removeChannel: async () => void seen.push("remove"),
  };
  return {
    client: client as unknown as Parameters<typeof watchPapers>[0],
    seen,
    event: () => event(),
    status: (value: string) => status(value),
  };
}

test("the token is set before joining; joining and every event cause a read", async () => {
  const realtime = fakeRealtime();
  let changes = 0;
  const stop = watchPapers(realtime.client, "me", () => (changes += 1));
  await expect.poll(() => realtime.seen).toEqual(["on papers", "auth", "subscribe"]);
  realtime.status("CHANNEL_ERROR");
  expect(changes).toBe(0);
  realtime.status("SUBSCRIBED");
  realtime.event();
  expect(changes).toBe(2);
  stop();
  expect(realtime.seen.at(-1)).toBe("remove");
});

test("stopping before the token is ready never joins", async () => {
  const realtime = fakeRealtime();
  watchPapers(realtime.client, "me", () => {})();
  await new Promise((done) => setTimeout(done, 10));
  expect(realtime.seen).not.toContain("subscribe");
});

test("papers a worker has are read every 10 s; papers only waiting slow down, then stop", () => {
  expect(nextReadDelay(0, true)).toBe(10_000);
  expect(nextReadDelay(600_000, true)).toBe(10_000);
  expect(nextReadDelay(0, false)).toBe(10_000);
  expect(nextReadDelay(59_999, false)).toBe(10_000);
  expect(nextReadDelay(60_000, false)).toBe(60_000);
  expect(nextReadDelay(299_999, false)).toBe(60_000);
  expect(nextReadDelay(300_000, false)).toBeNull();
});

test("the paused sentence is not any status's sentence", () => {
  expect(Object.values(STATUS_TEXT)).not.toContain(PAUSED_TEXT);
});
