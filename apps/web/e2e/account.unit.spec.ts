import { expect, test } from "@playwright/test";

import {
  confirms,
  DeletionError,
  isGone,
  requestDeletion,
  SignInAgainError,
  waitUntilGone,
} from "../src/lib/account/delete";
import {
  buildExport,
  cardChunkIds,
  citer,
  collectData,
  exportedCard,
  IDS_PER_READ,
  pairMessages,
  readAll,
  type CardRow,
  type MessageRow,
} from "../src/lib/account/export";

const message = (
  role: "user" | "assistant",
  content: string,
  topic = "t1",
  cites: string[] = [],
): MessageRow => ({
  collection_id: topic,
  role,
  content,
  answer: role === "assistant" ? [{ text: content, citations: cites }] : null,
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

  test("an old sign-in is told apart from a failure", async () => {
    const send = (async () =>
      new Response(JSON.stringify({ detail: { code: "sign_in_again" } }), {
        status: 403,
      })) as typeof fetch;
    await expect(requestDeletion("tok", send)).rejects.toThrow(SignInAgainError);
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
    const paired = pairMessages(
      [
        message("user", "one"),
        message("user", "two"),
        message("assistant", "answer two"),
        message("assistant", "stray"),
      ],
      citer([], []),
    );
    expect(paired.map((p) => [p.question, p.answer])).toEqual([
      ["one", null],
      ["two", "answer two"],
    ]);
  });

  test("a citation names its paper and pages, or nothing if the paper is gone", () => {
    const paper = { id: "p1", collection_id: "t1", title: "On Sleep", created_at: "c" };
    const cite = citer(
      [{ ...paper, original_filename: "s.pdf" }],
      [
        { id: "k1", paper_id: "p1", page_start: 3, page_end: 4 },
        { id: "demo", paper_id: "not-mine", page_start: 1, page_end: 1 },
      ],
    );
    expect(cite("k1")).toEqual({
      paper: "On Sleep",
      file_name: "s.pdf",
      page_start: 3,
      page_end: 4,
    });
    const nothing = { paper: null, file_name: null, page_start: null, page_end: null };
    expect(cite("gone")).toEqual(nothing);
    expect(cite("demo")).toEqual(nothing);
  });

  test("files papers and questions under their own topic", () => {
    const data = buildExport(
      [
        { id: "t1", name: "Sleep", created_at: "a" },
        { id: "t2", name: "Memory", created_at: "b" },
      ],
      [{ id: "p", collection_id: "t2", title: null, original_filename: "m.pdf", created_at: "c" }],
      [message("user", "why?", "t1")],
      [],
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
      {
        collections: [{ id: "t1", name: "Sleep", created_at: "a" }],
        papers: [],
        messages: [],
        gap_ideas: [],
      },
      filters,
    );
    await collectData(client, "me");
    expect([...new Set(filters)]).toEqual([
      "collections owner_id=me",
      "papers collection_id in t1",
      "messages collection_id in t1",
      "gap_ideas collection_id in t1",
    ]);
  });

  test("asks for cited passages once each, a hundred at a time", async () => {
    const ids = Array.from({ length: IDS_PER_READ + 1 }, (_, i) => `k${i}`);
    const filters: string[] = [];
    const client = fakeClient(
      {
        collections: [{ id: "t1", name: "Sleep", created_at: "a" }],
        papers: [],
        messages: [message("user", "q"), message("assistant", "a", "t1", [...ids, "k0"])],
        chunks: [],
        gap_ideas: [],
      },
      filters,
    );
    await collectData(client, "me");
    const asked = filters.filter((f) => f.startsWith("chunks id in "));
    expect(asked.map((f) => f.slice("chunks id in ".length).split(",").length)).toEqual([
      IDS_PER_READ,
      1,
    ]);
  });

  test("a read that fails fails the download, and no topics means no further reads", async () => {
    await expect(collectData(fakeClient({}, []), "me")).rejects.toThrow("could not be read");
    const filters: string[] = [];
    const data = await collectData(fakeClient({ collections: [] }, filters), "me");
    expect(data.topics).toEqual([]);
    expect(filters).toEqual(["collections owner_id=me"]);
  });

  const CARD: CardRow = {
    paper_id: "p",
    created_at: "2026-12-20T00:00:00Z",
    citations: {
      question: [{ text: "It asks why.", chunks: ["c1"] }],
      findings: [{ text: "It found x.", chunks: ["c1", "gone"] }],
    },
  };
  const cite = citer(
    [{ id: "p", collection_id: "t1", title: "T", original_filename: "t.pdf", created_at: "c" }],
    [{ id: "c1", paper_id: "p", page_start: 2, page_end: 2 }],
  );

  test("a card's fields keep their sentences and pages, and an empty field is null", () => {
    const card = exportedCard(CARD, cite);
    expect(card?.made_at).toBe("2026-12-20T00:00:00Z");
    expect(card?.fields.question).toEqual([
      {
        text: "It asks why.",
        citations: [{ paper: "T", file_name: "t.pdf", page_start: 2, page_end: 2 }],
      },
    ]);
    expect(card?.fields.findings?.[0].citations[1].paper).toBeNull();
    expect([card?.fields.method, card?.fields.data, card?.fields.limitations]).toEqual([
      null,
      null,
      null,
    ]);
    expect(exportedCard(undefined, cite)).toBeNull();
    expect(exportedCard({ ...CARD, citations: null }, cite)?.fields.question).toBeNull();
  });

  test("lists the passages cards cite, and puts a card on its paper", () => {
    expect(cardChunkIds([CARD, { ...CARD, citations: null }])).toEqual(["c1", "c1", "gone"]);
    const data = buildExport(
      [{ id: "t1", name: "Sleep", created_at: "a" }],
      [
        { id: "p", collection_id: "t1", title: "T", original_filename: "t.pdf", created_at: "c" },
        { id: "q", collection_id: "t1", title: "U", original_filename: "u.pdf", created_at: "d" },
      ],
      [],
      [{ id: "c1", paper_id: "p", page_start: 2, page_end: 2 }],
      new Date("2026-12-12T00:00:00Z"),
      [CARD],
    );
    expect(data.topics[0].papers.map((paper) => paper.card !== null)).toEqual([true, false]);
  });

  test("reads cards by the student's paper ids, and their cited passages", async () => {
    const filters: string[] = [];
    const client = fakeClient(
      {
        collections: [
          { id: "t1", name: "Sleep", created_at: "a", research_topic: "Sleep and memory" },
        ],
        papers: [
          { id: "p", collection_id: "t1", title: "T", original_filename: "t.pdf", created_at: "c" },
        ],
        messages: [],
        paper_cards: [CARD],
        relevance: [{ paper_id: "p", verdict: "partly", reason: "Some.", topic: "Sleep" }],
        stated_gaps: [
          { paper_id: "p", items: [{ quote: "Left for later.", label: "Later", page_start: 3 }] },
        ],
        gap_ideas: [
          { collection_id: "t1", ideas: [{ idea: "I", why: "W", quotes: [{ quote: "Q" }] }] },
        ],
        chunks: [{ id: "c1", paper_id: "p", page_start: 2, page_end: 2 }],
      },
      filters,
    );
    const data = await collectData(client, "me");
    expect(filters).toContain("paper_cards paper_id in p");
    expect(filters).toContain("chunks id in c1,gone");
    expect(data.topics[0].papers[0].card?.fields.question?.[0].citations[0].page_start).toBe(2);
    expect(filters).toContain("relevance paper_id in p");
    expect(filters).toContain("stated_gaps paper_id in p");
    const [topic] = data.topics;
    expect(topic.research_topic).toBe("Sleep and memory");
    expect(topic.papers[0].relevance).toEqual({
      label: "partly",
      reason: "Some.",
      checked_against: "Sleep",
    });
    expect(topic.papers[0].stated_gaps).toEqual([
      { quote: "Left for later.", label: "Later", page: 3 },
    ]);
    expect(topic.ideas_suggested_by_litlens).toEqual([{ idea: "I", why: "W", quotes: ["Q"] }]);
  });

  test("a topic with nothing checked exports nulls, not empty lists", () => {
    const data = buildExport(
      [{ id: "t", name: "N", created_at: "a" }],
      [{ id: "p", collection_id: "t", title: null, original_filename: "f.pdf", created_at: "c" }],
      [],
      [],
      new Date(0),
    );
    expect(data.topics[0].research_topic).toBeNull();
    expect(data.topics[0].ideas_suggested_by_litlens).toBeNull();
    expect(data.topics[0].papers[0].relevance).toBeNull();
    expect(data.topics[0].papers[0].stated_gaps).toBeNull();
  });
});
