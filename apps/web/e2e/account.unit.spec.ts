import { expect, test } from "@playwright/test";

import {
  confirms,
  DeletionError,
  isGone,
  requestDeletion,
  waitUntilGone,
} from "../src/lib/account/delete";
import {
  buildExport,
  collectData,
  pairMessages,
  readAll,
  type MessageRow,
} from "../src/lib/account/export";

const message = (role: "user" | "assistant", content: string, topic = "t1"): MessageRow => ({
  collection_id: topic,
  role,
  content,
  created_at: "2026-12-12T10:00:00Z",
});

test.describe("the confirmation", () => {
  test("accepts the words, however the phone capitalised them", () => {
    expect(confirms("delete my account")).toBe(true);
    expect(confirms("  Delete My Account ")).toBe(true);
    for (const typed of ["", "delete", "delete my accounts", "delete  my account"]) {
      expect(confirms(typed)).toBe(false);
    }
  });
});

test.describe("asking and waiting", () => {
  test("the request carries the token and the words, and reads whether the worker started", async () => {
    const sent: { url: string; init?: RequestInit }[] = [];
    const send = (async (url: string, init?: RequestInit) => {
      sent.push({ url, init });
      return new Response(JSON.stringify({ started: true }), { status: 202 });
    }) as typeof fetch;
    expect(await requestDeletion("tok", send)).toEqual({ started: true });
    expect(sent[0].url).toBe("/api/v1/account/delete");
    expect(sent[0].init?.headers).toMatchObject({ Authorization: "Bearer tok" });
    expect(sent[0].init?.body).toBe('{"confirm":"delete my account"}');
  });

  test("a refusal is an error", async () => {
    const send = (async () => new Response("{}", { status: 502 })) as typeof fetch;
    await expect(requestDeletion("tok", send)).rejects.toThrow(DeletionError);
  });

  test("only 'no such user' means the account is gone", () => {
    expect(isGone({ error: { code: "user_not_found" } })).toBe(true);
    expect(isGone({ error: null })).toBe(false);
    expect(isGone({ error: { code: "session_not_found" } })).toBe(false);
    expect(isGone({ error: {} })).toBe(false);
  });

  test("it keeps asking until the account is gone, through network faults", async () => {
    const answers = [
      async () => ({ error: null }),
      async () => Promise.reject(new Error("offline")),
      async () => ({ error: { code: "user_not_found" } }),
    ];
    let asked = 0;
    expect(await waitUntilGone(() => answers[asked++](), { wait: async () => {} })).toBe(true);
    expect(asked).toBe(3);
  });

  test("it gives up after its tries, without pausing after the last", async () => {
    let asked = 0;
    let waited = 0;
    const gone = await waitUntilGone(
      async () => {
        asked += 1;
        return { error: null };
      },
      { tries: 3, wait: async () => void (waited += 1) },
    );
    expect([gone, asked, waited]).toEqual([false, 3, 2]);
  });
});

test.describe("the download", () => {
  test("pairs each question with the answer after it", () => {
    const paired = pairMessages([
      message("user", "one"),
      message("user", "two"),
      message("assistant", "answer two"),
      message("assistant", "stray"),
    ]);
    expect(paired.map((p) => [p.question, p.answer])).toEqual([
      ["one", null],
      ["two", "answer two"],
    ]);
  });

  test("files papers and questions under their own topic", () => {
    const data = buildExport(
      [
        { id: "t1", name: "Sleep", created_at: "a" },
        { id: "t2", name: "Memory", created_at: "b" },
      ],
      [{ collection_id: "t2", title: null, original_filename: "m.pdf", created_at: "c" }],
      [message("user", "why?", "t1")],
      new Date("2026-12-12T00:00:00Z"),
    );
    expect(data.exported_at).toBe("2026-12-12T00:00:00.000Z");
    expect(data.topics.map((t) => [t.name, t.papers.length, t.saved_questions.length])).toEqual([
      ["Sleep", 0, 1],
      ["Memory", 1, 0],
    ]);
  });

  test("reads every page, even when the server's pages are short", async () => {
    const stored = [1, 2, 3, 4, 5];
    expect(await readAll(async (from) => stored.slice(from, from + 2))).toEqual(stored);
  });

  /** A pretend client that records how each table was filtered. */
  function fakeClient(tables: Record<string, unknown[]>, filters: string[]) {
    return {
      from(table: string) {
        let from = 0;
        const query = {
          select: () => query,
          order: () => query,
          eq: (column: string, value: string) => {
            filters.push(`${table} ${column}=${value}`);
            return query;
          },
          in: (column: string, values: string[]) => {
            filters.push(`${table} ${column} in ${values.join()}`);
            return query;
          },
          range: (start: number) => {
            from = start;
            return query;
          },
          then: (done: (reply: unknown) => void) =>
            done(
              tables[table]
                ? { data: tables[table].slice(from), error: null }
                : { data: null, error: {} },
            ),
        };
        return query;
      },
    } as unknown as Parameters<typeof collectData>[0];
  }

  test("asks only for the student's topics, and only inside them", async () => {
    const filters: string[] = [];
    const client = fakeClient(
      { collections: [{ id: "t1", name: "Sleep", created_at: "a" }], papers: [], messages: [] },
      filters,
    );
    await collectData(client, "me");
    expect([...new Set(filters)]).toEqual([
      "collections owner_id=me",
      "papers collection_id in t1",
      "messages collection_id in t1",
    ]);
  });

  test("a read that fails fails the download, and no topics means no further reads", async () => {
    await expect(collectData(fakeClient({}, []), "me")).rejects.toThrow("could not be read");
    const filters: string[] = [];
    const data = await collectData(fakeClient({ collections: [] }, filters), "me");
    expect(data.topics).toEqual([]);
    expect(filters).toEqual(["collections owner_id=me"]);
  });
});
