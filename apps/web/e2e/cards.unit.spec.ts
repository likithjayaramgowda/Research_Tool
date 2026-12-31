import { expect, test } from "@playwright/test";

import { makeCard } from "../src/lib/cards/make";
import {
  STOP_THE_RUN,
  WAIT_AND_RETRY,
  cardRefusal,
  noFieldFilled,
  removedFromCard,
} from "../src/lib/cards/messages";
import { IDS_PER_READ, loadCards, none } from "../src/lib/cards/read";
import { CARD_FIELDS, LEFT_OUT, NOT_FOUND, emptyFields, hasText } from "../src/lib/cards/types";
import {
  CHECKED_BY_PERSON,
  CHECK_THIS_ONE,
  NOT_DOUBLE_CHECKED,
  WRITTEN_BY_AI,
} from "../src/lib/cards/messages";
import { type WireCardReply, cardFromReply, cardFromRow, checkedOf } from "../src/lib/cards/wire";
import { AskError } from "../src/lib/questions/ask";

const reply = (over: Partial<WireCardReply> = {}): WireCardReply => ({
  status: "made",
  message: null,
  paper_id: "p1",
  fields: {
    question: [{ id: "question1", text: "Why?", citations: ["c1"] }],
    method: [],
    data: [],
    findings: [
      { id: "findings1", text: "It worked.", citations: ["c1", "c2"] },
      { id: "findings2", text: "Twice.", citations: ["c2"] },
    ],
    limitations: [],
  },
  left_out: [],
  sources: [],
  papers: [],
  removed: 0,
  remaining: 7,
  model: "m",
  prompt_version: "card@1",
  usage: null,
  ...over,
});

test.describe("a card from the reply that made it", () => {
  test("every sentence keeps its passages, and ids are unique across papers", () => {
    const card = cardFromReply(reply());
    expect(card.paperId).toBe("p1");
    expect(card.fields.findings.map((s) => s.citations)).toEqual([["c1", "c2"], ["c2"]]);
    expect(card.fields.findings[0].id).toBe("p1-findings1");
    expect(card.fields.method).toEqual([]);
  });

  test("a missing field is an empty one", () => {
    const partial = reply();
    delete (partial.fields as Partial<typeof partial.fields>).data;
    expect(cardFromReply(partial).fields.data).toEqual([]);
  });
});

test.describe("a card from its saved row", () => {
  test("each sentence comes with the passages it rests on", () => {
    const card = cardFromRow({
      paper_id: "p1",
      citations: { findings: [{ text: "It worked.", chunks: ["c1"] }] },
    });
    expect(card.fields.findings).toEqual([
      { id: "p1-findings1", text: "It worked.", citations: ["c1"] },
    ]);
    expect(card.fields.question).toEqual([]);
  });

  test("a sentence with nothing to cite is never shown", () => {
    const card = cardFromRow({
      paper_id: "p1",
      citations: {
        data: [
          { text: "No passages.", chunks: [] },
          { text: "   ", chunks: ["c1"] },
          { text: "Fine.", chunks: ["c1"] },
          { chunks: ["c1"] },
        ],
      },
    });
    expect(card.fields.data.map((s) => s.text)).toEqual(["Fine."]);
  });

  test("a row with no usable citations is an empty card, not an error", () => {
    for (const citations of [null, "x", [], {}, { findings: "nope" }]) {
      expect(hasText(cardFromRow({ paper_id: "p", citations }))).toBe(false);
    }
  });
});

test("the five fields, in order, and the sentence for an empty one", () => {
  expect(CARD_FIELDS.map((f) => f.key)).toEqual([
    "question",
    "method",
    "data",
    "findings",
    "limitations",
  ]);
  expect(Object.keys(emptyFields())).toEqual(CARD_FIELDS.map((f) => f.key));
  expect(NOT_FOUND).toBe("Not found in the passages LitLens read.");
  expect(LEFT_OUT).toBe("Left out: LitLens could not confirm it in the passages.");
  expect(hasText({ paperId: "p", fields: emptyFields(), leftOut: [], checked: "none" })).toBe(
    false,
  );
});

test.describe("fields that were left out", () => {
  test("a reply names them, only if the field really is empty and is a real field", () => {
    const card = cardFromReply(
      reply({ left_out: ["data", "findings", "nonsense" as never, "limitations"] }),
    );
    // findings has sentences, so it was not left out; "nonsense" is not a field.
    expect(card.leftOut).toEqual(["data", "limitations"]);
  });

  test("a saved row names them the same way, and an old row without the column has none", () => {
    const citations = { question: [{ text: "Why?", chunks: ["c1"] }] };
    expect(
      cardFromRow({ paper_id: "p", citations, left_out: ["method", "question"] }).leftOut,
    ).toEqual(["method"]);
    expect(cardFromRow({ paper_id: "p", citations }).leftOut).toEqual([]);
    expect(cardFromRow({ paper_id: "p", citations, left_out: "data" }).leftOut).toEqual([]);
  });
});

test.describe("the second reader's warnings and who checked a card", () => {
  const withNote = { question: [{ text: "Why?", chunks: ["c1"], note: "The number is wrong." }] };

  test("a reply carries each note and says whether a second model read the card", () => {
    const card = cardFromReply(
      reply({
        checked: "model",
        fields: {
          ...reply().fields,
          question: [{ id: "question1", text: "Why?", citations: ["c1"], note: "Not stated." }],
        },
      }),
    );
    expect(card.checked).toBe("model");
    expect(card.fields.question[0].note).toBe("Not stated.");
    expect(card.fields.findings[0].note).toBeUndefined();
  });

  test("a saved row keeps its notes, and the demo's cards show none", () => {
    expect(cardFromRow({ paper_id: "p", citations: withNote }).fields.question[0].note).toBe(
      "The number is wrong.",
    );
    const demo = cardFromRow({ paper_id: "p", citations: withNote, checked: "person" });
    expect(demo.fields.question[0].note).toBeUndefined();
    expect(demo.checked).toBe("person");
  });

  test("a note must be real text of a sensible length: nothing else reaches the page", () => {
    const odd = (note: unknown) =>
      cardFromRow({
        paper_id: "p",
        citations: { question: [{ text: "Why?", chunks: ["c1"], note }] },
      }).fields.question[0].note;
    expect(odd("  two   words \n here ")).toBe("two words here");
    expect(odd("")).toBeUndefined();
    expect(odd("   ")).toBeUndefined();
    expect(odd(42)).toBeUndefined();
    expect(odd({ html: "<b>" })).toBeUndefined();
    expect(odd("x".repeat(300))).toHaveLength(300);
    expect(odd("x".repeat(301))).toBeUndefined();
  });

  test("anything but model or person means nobody checked it", () => {
    expect(checkedOf("model")).toBe("model");
    expect(checkedOf("person")).toBe("person");
    for (const odd of ["none", "", "MODEL", undefined, null, 1, { x: 1 }]) {
      expect(checkedOf(odd)).toBe("none");
    }
    expect(cardFromRow({ paper_id: "p", citations: withNote }).checked).toBe("none");
    expect(cardFromReply(reply()).checked).toBe("none");
  });

  test("the words are fixed", () => {
    expect(CHECKED_BY_PERSON).toBe("Written by AI, checked by a person");
    expect(NOT_DOUBLE_CHECKED).toBe("Not double-checked.");
    expect(CHECK_THIS_ONE).toBe("Check this one:");
    expect(WRITTEN_BY_AI).toContain("Written by AI from this paper.");
  });
});

test.describe("asking the API for a card", () => {
  const answer = (status: number, body: unknown) =>
    (async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      })) as typeof fetch;

  test("sends the paper's id with the student's own token", async () => {
    let seen: { url: string; init?: RequestInit } | null = null;
    const fetcher = (async (url: string, init?: RequestInit) => {
      seen = { url, init };
      return new Response(JSON.stringify(reply()), { status: 200 });
    }) as unknown as typeof fetch;
    const got = await makeCard("tok", "a/b", fetcher);
    expect(got.status).toBe("made");
    expect(seen!.url).toBe("/api/v1/papers/a%2Fb/card");
    expect(seen!.init?.method).toBe("POST");
    expect((seen!.init?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  test("a refusal is thrown with the API's own code", async () => {
    const refused = answer(429, { detail: { code: "allowance_spent" } });
    await expect(makeCard("t", "p", refused)).rejects.toMatchObject({ code: "allowance_spent" });
  });

  test("a 401 without a code is not-signed-in, any other failure an outage", async () => {
    await expect(makeCard("t", "p", answer(401, {}))).rejects.toMatchObject({
      code: "not_signed_in",
    });
    await expect(makeCard("t", "p", answer(500, null))).rejects.toMatchObject({
      code: "provider_unavailable",
    });
  });

  test("a reply that is not a card is an outage, and a dropped network is its own code", async () => {
    await expect(makeCard("t", "p", answer(200, { nonsense: 1 }))).rejects.toMatchObject({
      code: "provider_unavailable",
    });
    const dropped = (async () => {
      throw new TypeError("offline");
    }) as typeof fetch;
    await expect(makeCard("t", "p", dropped)).rejects.toEqual(new AskError("network"));
  });
});

test.describe("the words for a card that did not come", () => {
  test("a spent allowance names cards, not questions", () => {
    expect(cardRefusal("allowance_spent")).toContain("cards");
    expect(cardRefusal("allowance_spent")).not.toContain("questions");
  });

  test("other refusals use the shared wording, and unknown ones read as an outage", () => {
    expect(cardRefusal("provider_busy")).toContain("busy");
    expect(cardRefusal("something_new")).toBe(cardRefusal("provider_unavailable"));
  });

  test("busy and in-flight are waited out; the daily limits end a whole run", () => {
    expect([...WAIT_AND_RETRY].sort()).toEqual(["provider_busy", "question_in_flight"]);
    for (const code of ["allowance_spent", "ceiling_reached", "provider_exhausted"]) {
      expect(STOP_THE_RUN.has(code)).toBe(true);
      expect(WAIT_AND_RETRY.has(code)).toBe(false);
    }
    expect(STOP_THE_RUN.has("provider_unavailable")).toBe(false);
  });

  test("the notes say what happened to the sentences and to the charge", () => {
    expect(noFieldFilled()).toContain("no card was saved");
    expect(removedFromCard(1)).toContain("One sentence");
    expect(removedFromCard(3)).toContain("3 sentences");
  });
});

test.describe("reading the saved cards", () => {
  /** A Supabase client that answers each table from a list and remembers what was asked. */
  function fake(tables: Record<string, unknown[]>, fail = false) {
    const asked: { table: string; column: string; ids: string[] }[] = [];
    const client = {
      from: (table: string) => ({
        select: () => ({
          in: async (column: string, ids: string[]) => {
            asked.push({ table, column, ids });
            if (fail) return { data: null, error: new Error("no") };
            return { data: tables[table] ?? [], error: null };
          },
        }),
      }),
    };
    return { client: client as never, asked };
  }

  test("no papers means no reads at all", async () => {
    const { client, asked } = fake({});
    expect(await loadCards(client, [])).toEqual(none());
    expect(asked).toEqual([]);
  });

  test("cards, the passages they cite and the papers come back together", async () => {
    const { client, asked } = fake({
      paper_cards: [
        {
          paper_id: "p1",
          checked: "person",
          citations: { data: [{ text: "T.", chunks: ["c1"] }] },
        },
      ],
      chunks: [
        { chunk_id: "c1", paper_id: "p1", page_start: 3, page_end: 4, section: null, text: "x" },
      ],
      papers: [{ id: "p1", title: "A Paper", authors: [], year: 2020 }],
    });
    const found = await loadCards(client, ["p1"]);
    expect(found.cards[0].fields.data[0].citations).toEqual(["c1"]);
    expect(found.cards[0].checked).toBe("person");
    expect(found.passages).toEqual([{ id: "c1", paperId: "p1", page: 3, pageEnd: 4, text: "x" }]);
    expect(found.papers[0]).toMatchObject({ id: "p1", title: "A Paper", year: 2020 });
    expect(asked.map((a) => a.table)).toEqual(["paper_cards", "chunks", "papers"]);
  });

  test("passage ids are asked for in pieces the address can hold", async () => {
    const ids = Array.from({ length: IDS_PER_READ * 2 + 1 }, (_, i) => `c${i}`);
    const { client, asked } = fake({
      paper_cards: [{ paper_id: "p1", citations: { data: [{ text: "T.", chunks: ids }] } }],
    });
    await loadCards(client, ["p1"]);
    const chunkReads = asked.filter((a) => a.table === "chunks");
    expect(chunkReads.map((a) => a.ids.length)).toEqual([IDS_PER_READ, IDS_PER_READ, 1]);
  });

  test("a failed read is an error, never an empty card list", async () => {
    await expect(loadCards(fake({}, true).client, ["p1"])).rejects.toThrow();
  });
});
