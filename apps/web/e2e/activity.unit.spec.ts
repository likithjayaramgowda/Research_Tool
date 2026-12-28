import { expect, test } from "@playwright/test";

import {
  type KeyValueStore,
  activityKey,
  afterCard,
  cardsLeftText,
  parseAllowance,
  questionsLeftText,
  recordActivityOnce,
} from "../src/lib/auth/activity";

// What record_usage('activity') returns for a fresh anonymous session (D24a, D25).
const FROM_DB = {
  questions: { allowance: 3, used: 0, remaining: 3 },
  gap_checks: { allowance: 0, used: 0, remaining: 0 },
  paper_cards: { allowance: 0, used: 0, remaining: 0 },
};
const PARSED = {
  questions: { allowance: 3, used: 0, remaining: 3 },
  gapChecks: { allowance: 0, used: 0, remaining: 0 },
  paperCards: { allowance: 0, used: 0, remaining: 0 },
};

function memoryStore(): KeyValueStore & { data: Map<string, string> } {
  const data = new Map<string, string>();
  return {
    data,
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => void data.set(key, value),
  };
}

let n = 0;
const freshSession = () => `session-${++n}-${Math.random()}`;

test("parseAllowance reads the database's shape", () => {
  expect(parseAllowance(FROM_DB)).toEqual(PARSED);
});

test("parseAllowance refuses anything else", () => {
  for (const bad of [
    null,
    7,
    "x",
    {},
    { questions: FROM_DB.questions },
    { ...FROM_DB, questions: { allowance: 3, used: 0 } },
    { ...FROM_DB, questions: { allowance: 3, used: -1, remaining: 4 } },
    { ...FROM_DB, questions: { allowance: "3", used: 0, remaining: 3 } },
    { ...FROM_DB, questions: { allowance: 2.5, used: 0, remaining: 2.5 } },
  ]) {
    expect(parseAllowance(bad)).toBeNull();
  }
});

test("activityKey is per session", () => {
  expect(activityKey("abc")).toBe("litlens:activity:abc");
});

test("pings once per session, then answers from storage", async () => {
  const store = memoryStore();
  const session = freshSession();
  let calls = 0;
  const ping = async () => (calls++, FROM_DB);
  expect(await recordActivityOnce(session, ping, store)).toEqual(PARSED);
  expect(await recordActivityOnce(session, ping, store)).toEqual(PARSED);
  expect(calls).toBe(1);
  expect(store.data.has(activityKey(session))).toBe(true);
});

test("two callers at once share one ping", async () => {
  const session = freshSession();
  let calls = 0;
  const ping = () => new Promise((resolve) => setTimeout(() => (calls++, resolve(FROM_DB)), 10));
  const [a, b] = await Promise.all([
    recordActivityOnce(session, ping, memoryStore()),
    recordActivityOnce(session, ping, memoryStore()),
  ]);
  expect(a).toEqual(PARSED);
  expect(b).toEqual(PARSED);
  expect(calls).toBe(1);
});

test("a new session pings again", async () => {
  const store = memoryStore();
  let calls = 0;
  const ping = async () => (calls++, FROM_DB);
  await recordActivityOnce(freshSession(), ping, store);
  await recordActivityOnce(freshSession(), ping, store);
  expect(calls).toBe(2);
});

test("a failed ping is not remembered, so the next try pings again", async () => {
  const store = memoryStore();
  const session = freshSession();
  let calls = 0;
  const failing = async () => {
    calls++;
    throw new Error("network");
  };
  expect(await recordActivityOnce(session, failing, store)).toBeNull();
  expect(await recordActivityOnce(session, async () => (calls++, FROM_DB), store)).toEqual(PARSED);
  expect(calls).toBe(2);
});

test("an answer of the wrong shape is not remembered either", async () => {
  const store = memoryStore();
  const session = freshSession();
  expect(await recordActivityOnce(session, async () => 7, store)).toBeNull();
  expect(store.data.size).toBe(0);
  expect(await recordActivityOnce(session, async () => FROM_DB, store)).toEqual(PARSED);
});

test("blocked storage still pings once per page load", async () => {
  const blocked: KeyValueStore = {
    getItem: () => {
      throw new Error("SecurityError");
    },
    setItem: () => {
      throw new Error("SecurityError");
    },
  };
  const session = freshSession();
  let calls = 0;
  const ping = async () => (calls++, FROM_DB);
  expect(await recordActivityOnce(session, ping, blocked)).toEqual(PARSED);
  expect(await recordActivityOnce(session, ping, null)).toEqual(PARSED);
  expect(calls).toBe(1);
});

test("garbage in storage is ignored", async () => {
  const store = memoryStore();
  const session = freshSession();
  store.data.set(activityKey(session), "{not json");
  expect(await recordActivityOnce(session, async () => FROM_DB, store)).toEqual(PARSED);
});

test("an activity answer from before paper cards still parses, with no card count", () => {
  const old: Record<string, unknown> = { ...FROM_DB };
  delete old.paper_cards;
  expect(parseAllowance(old)).toEqual({ ...PARSED, paperCards: null });
});

test("cardsLeftText", () => {
  const left = (remaining: number) =>
    cardsLeftText({ ...PARSED, paperCards: { allowance: 10, used: 10 - remaining, remaining } });
  expect(left(7)).toBe("7 cards left today");
  expect(left(1)).toBe("1 card left today");
  expect(left(0)).toBe("No cards left today");
  expect(cardsLeftText({ ...PARSED, paperCards: null })).toBeNull();
});

test("afterCard takes the API's count, clamped, and leaves the other allowances alone", () => {
  const start = { ...PARSED, paperCards: { allowance: 10, used: 0, remaining: 10 } };
  expect(afterCard(start, 7).paperCards).toEqual({ allowance: 10, used: 3, remaining: 7 });
  expect(afterCard(start, -2).paperCards?.remaining).toBe(0);
  expect(afterCard(start, 99).paperCards?.remaining).toBe(10);
  expect(afterCard(start, 7).questions).toEqual(start.questions);
  expect(afterCard(PARSED, 3)).toEqual({ ...PARSED, paperCards: PARSED.paperCards });
  const unknown = { ...PARSED, paperCards: null };
  expect(afterCard(unknown, 3)).toBe(unknown);
});

test("questionsLeftText", () => {
  const left = (remaining: number) =>
    questionsLeftText({ ...PARSED, questions: { allowance: 3, used: 3 - remaining, remaining } });
  expect(left(3)).toBe("3 questions left today");
  expect(left(1)).toBe("1 question left today");
  expect(left(0)).toBe("No questions left today");
});
