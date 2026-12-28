import { expect, test } from "@playwright/test";

import { type KeyValueStore, afterQuestion, rememberAllowance } from "../src/lib/auth/activity";
import { AskError, askQuestion, codeFrom } from "../src/lib/questions/ask";
import {
  isRefusalCode,
  noEvidenceMessage,
  refusalMessage,
  removedNote,
} from "../src/lib/questions/messages";
import {
  type WireAnswer,
  parseEvent,
  splitLines,
  toAnswerData,
  toPaper,
  toPassage,
  visibleDraft,
} from "../src/lib/questions/wire";

const ANSWER: WireAnswer = {
  status: "answered",
  message: null,
  question: "Does it?",
  sentences: [
    { id: "s1", text: "It does.", citations: ["c1"] },
    { id: "s2", text: "It also helps.", citations: ["c1"] },
  ],
  sources: [],
  papers: [],
  removed: 2,
  remaining: 4,
  model: "m",
  prompt_version: "answer@1",
  usage: { input_tokens: 10, output_tokens: 5 },
  timing: {},
};

test.describe("stream lines", () => {
  test("a line cut in two by the network is put back together", () => {
    const first = splitLines('{"type":"delta","text":"He');
    expect(first).toEqual({ lines: [], rest: '{"type":"delta","text":"He' });
    const second = splitLines(first.rest + 'llo"}\n{"type":"del');
    expect(second.lines).toEqual(['{"type":"delta","text":"Hello"}']);
    expect(second.rest).toBe('{"type":"del');
  });

  test("several lines in one chunk are all returned, blank lines dropped", () => {
    expect(splitLines("a\n\nb\nc\n").lines).toEqual(["a", "b", "c"]);
  });

  test("unknown or broken lines are ignored, known ones parse", () => {
    expect(parseEvent("not json")).toBeNull();
    expect(parseEvent('{"type":"surprise"}')).toBeNull();
    expect(parseEvent("[1]")).toBeNull();
    expect(parseEvent('{"type":"start","remaining":3}')).toEqual({ type: "start", remaining: 3 });
  });

  test("a draft hides the other brackets some models cite with too", () => {
    expect(visibleDraft("Errors rose【8】. Light helped［2，3］. Both【1†L3-L7】.")).toBe(
      "Errors rose. Light helped. Both.",
    );
  });

  test("a draft never shows anything that looks like a citation", () => {
    expect(visibleDraft("Errors rose [1]. Light helped [2, 3] and more [10].")).toBe(
      "Errors rose. Light helped and more.",
    );
    expect(visibleDraft("Array a[i] is not a citation.")).toBe("Array a[i] is not a citation.");
  });

  for (const tag of [
    "\nNOT COVERED: ",
    " NOT COVERED: ",
    "\nNot covered: ",
    "\n**NOT COVERED:** ",
  ]) {
    test(`no cut of the stream shows a marker or the tag ${JSON.stringify(tag)}`, () => {
      const full = `Errors rose【8†L1-L4】. Light helped［2，3］ here [1].${tag}the dose`;
      for (let end = 0; end <= full.length; end++) {
        const shown = visibleDraft(full.slice(0, end));
        expect(shown, `cut at ${end}`).not.toMatch(/[【】［］[\]†*]|not\s*cov|\bNOT?\b|dose/i);
      }
      expect(visibleDraft(full)).toBe("Errors rose. Light helped here.");
    });
  }

  test("a reply that is only the tag shows nothing, however far it has arrived", () => {
    const full = "NOT COVERED: how it is computed";
    for (let end = 0; end <= full.length; end++) expect(visibleDraft(full.slice(0, end))).toBe("");
  });

  test("ordinary words that begin like the tag come back as soon as they differ", () => {
    expect(visibleDraft("Not all trials agreed.")).toBe("Not all trials agreed.");
    expect(visibleDraft("The effect is not covered: it grew.")).toBe(
      "The effect is not covered: it grew.",
    );
    expect(visibleDraft("NOTES were kept.")).toBe("NOTES were kept.");
  });
});

function streamOf(...chunks: string[]): Response {
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    }),
    { status: 200 },
  );
}

const handlers = () => {
  const seen: string[] = [];
  return {
    seen,
    handlers: {
      onStart: (r: number | null) => void seen.push(`start ${r}`),
      onDraft: (t: string) => void seen.push(`draft ${t}`),
      onFinal: (a: WireAnswer) => void seen.push(`final ${a.status}`),
    },
  };
};

test.describe("asking", () => {
  test("the events arrive in order, whatever the chunking", async () => {
    const line = (event: unknown) => JSON.stringify(event) + "\n";
    const all =
      line({ type: "start", remaining: 3 }) +
      line({ type: "delta", text: "Hi " }) +
      line({ type: "final", answer: ANSWER });
    const { seen, handlers: h } = handlers();
    // Cut mid-line, in the middle of a multi-byte character's neighbourhood.
    const fetcher = (() =>
      Promise.resolve(
        streamOf(all.slice(0, 20), all.slice(20, 60), all.slice(60)),
      )) as unknown as typeof fetch;
    await askQuestion("tok", "Q?", "library", h, undefined, [], fetcher);
    expect(seen).toEqual(["start 3", "draft Hi ", "final answered"]);
  });

  test("the question and the scope go to the API with the visitor's own token", async () => {
    let request: { url: string; init: RequestInit } | undefined;
    const fetcher = ((url: string, init: RequestInit) => {
      request = { url, init };
      return Promise.resolve(streamOf(JSON.stringify({ type: "final", answer: ANSWER }) + "\n"));
    }) as unknown as typeof fetch;
    await askQuestion("tok", "Q?", "demo", handlers().handlers, undefined, [], fetcher);
    expect(request?.url).toBe("/api/v1/questions");
    expect(JSON.parse(String(request?.init.body))).toEqual({ question: "Q?", scope: "demo" });
    expect((request?.init.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  test("a refusal before the answer is an AskError with the API's code", async () => {
    const fetcher = (() =>
      Promise.resolve(
        new Response(JSON.stringify({ detail: { code: "allowance_spent" } }), { status: 429 }),
      )) as unknown as typeof fetch;
    await expect(
      askQuestion("tok", "Q?", "library", handlers().handlers, undefined, [], fetcher),
    ).rejects.toMatchObject({ code: "allowance_spent" });
  });

  test("an error event after the answer started ends in that error", async () => {
    const body =
      JSON.stringify({ type: "start", remaining: 2 }) +
      "\n" +
      JSON.stringify({ type: "error", code: "provider_unavailable" }) +
      "\n";
    const fetcher = (() => Promise.resolve(streamOf(body))) as unknown as typeof fetch;
    await expect(
      askQuestion("tok", "Q?", "library", handlers().handlers, undefined, [], fetcher),
    ).rejects.toMatchObject({ code: "provider_unavailable" });
  });

  test("a stream that ends without a final answer is a network error, not silence", async () => {
    const fetcher = (() =>
      Promise.resolve(
        streamOf(JSON.stringify({ type: "delta", text: "half" }) + "\n"),
      )) as unknown as typeof fetch;
    await expect(
      askQuestion("tok", "Q?", "library", handlers().handlers, undefined, [], fetcher),
    ).rejects.toBeInstanceOf(AskError);
  });

  test("a dropped connection is a network error", async () => {
    const fetcher = (() =>
      Promise.reject(new TypeError("fetch failed"))) as unknown as typeof fetch;
    await expect(
      askQuestion("tok", "Q?", "library", handlers().handlers, undefined, [], fetcher),
    ).rejects.toMatchObject({ code: "network" });
  });

  test("codes come from the body, with a sensible fallback", () => {
    expect(codeFrom(429, { detail: { code: "ceiling_reached" } })).toBe("ceiling_reached");
    expect(codeFrom(401, null)).toBe("not_signed_in");
    expect(codeFrom(500, "weird")).toBe("provider_unavailable");
  });
});

test.describe("wording", () => {
  test("the paused ceiling and an exhausted provider read the same, as decided", () => {
    expect(refusalMessage("ceiling_reached")).toBe(refusalMessage("provider_exhausted"));
    expect(refusalMessage("allowance_spent")).not.toBe(refusalMessage("ceiling_reached"));
  });

  test("a busy provider (per minute) is not the daily message and promises no more than a minute", () => {
    expect(refusalMessage("provider_busy")).not.toBe(refusalMessage("provider_exhausted"));
    expect(refusalMessage("provider_busy")).toContain("a minute");
    expect(refusalMessage("provider_busy")).not.toMatch(/today|allowance|used up/i);
    expect(refusalMessage("provider_exhausted")).toMatch(/today/);
  });

  test("the paused message says the demo answers still work (D24c)", () => {
    expect(refusalMessage("provider_exhausted")).toContain("The demo answers still work");
  });

  test("every code the API can refuse a question with has its own sentence", () => {
    for (const code of [
      "question_empty",
      "question_too_long",
      "allowance_spent",
      "ceiling_reached",
      "provider_exhausted",
      "provider_busy",
      "provider_unavailable",
      "search_unavailable",
      "supabase_unavailable",
      "not_signed_in",
      "library_needs_account",
      "ai_not_configured",
      "network",
    ]) {
      expect(isRefusalCode(code), code).toBe(true);
      expect(refusalMessage(code).length).toBeGreaterThan(10);
    }
  });

  test("an unknown code never shows a provider's words, only the generic sentence", () => {
    expect(refusalMessage("context_length_exceeded")).toBe(refusalMessage("provider_unavailable"));
  });

  test("the can't-find refusal names the papers it looked in", () => {
    expect(noEvidenceMessage("library")).toContain("your papers");
    expect(noEvidenceMessage("demo")).toContain("demo papers");
  });

  test("the removed-sentences note counts", () => {
    expect(removedNote(1)).toContain("One sentence");
    expect(removedNote(3)).toContain("3 sentences");
  });
});

test.describe("the answer, as the components draw it", () => {
  test("sentence ids are unique across questions, and every sentence is cited", () => {
    const first = toAnswerData("q1", ANSWER);
    const second = toAnswerData("q2", ANSWER);
    expect(first.sentences.map((s) => s.id)).toEqual(["q1-s1", "q1-s2"]);
    expect(second.sentences[0].id).toBe("q2-s1");
    expect(first.sentences.every((s) => s.citations.length > 0)).toBe(true);
    expect(first.removed).toBe(2);
  });

  test("a paper keeps its arXiv ID, which is what makes it a preprint", () => {
    const wire = { id: "p", title: "T", authors: [], year: 2023, journal: null, volume: null };
    const rest = { issue: null, page_range: null, doi: null, publisher: null, page_count: 3 };
    expect(toPaper({ ...wire, ...rest, arxiv_id: "2309.15217" }).arxivId).toBe("2309.15217");
  });

  test("a paper keeps exactly what the API knew and invents nothing", () => {
    const paper = toPaper({
      id: "p",
      title: null,
      authors: [{ family: "Lewis", given: "Patrick" }, { full: "OpenAI" }, {}],
      year: null,
      journal: null,
      volume: "",
      issue: null,
      page_range: null,
      doi: null,
      publisher: null,
      page_count: null,
    });
    expect(paper.arxivId).toBeUndefined();
    expect(paper.title).toBe("");
    expect(paper.year).toBeUndefined();
    expect(paper.volume).toBeUndefined();
    expect(paper.journal).toBeUndefined();
    // An author with no name at all is dropped; one known only by a full name is kept as given.
    expect(paper.authors).toEqual([
      { family: "Lewis", given: "Patrick" },
      { family: "", given: "", full: "OpenAI" },
    ]);
  });

  test("a passage that runs onto the next page says so", () => {
    const base = { chunk_id: "c", paper_id: "p", section: null, text: "t" };
    expect(toPassage({ ...base, page_start: 4, page_end: 4 }).pageEnd).toBeUndefined();
    expect(toPassage({ ...base, page_start: 4, page_end: 5 })).toMatchObject({
      id: "c",
      page: 4,
      pageEnd: 5,
    });
  });
});

test.describe("the allowance after a question", () => {
  const FROM_ACTIVITY = {
    questions: { allowance: 10, used: 0, remaining: 10 },
    gapChecks: { allowance: 1, used: 0, remaining: 1 },
    paperCards: { allowance: 10, used: 0, remaining: 10 },
  };

  test("the count that is left comes from the API and the daily allowance from the read", () => {
    const next = afterQuestion(FROM_ACTIVITY, 7);
    expect(next.questions).toEqual({ allowance: 10, used: 3, remaining: 7 });
    expect(next.gapChecks).toEqual(FROM_ACTIVITY.gapChecks);
  });

  test("it never goes below zero or above the allowance", () => {
    expect(afterQuestion(FROM_ACTIVITY, -4).questions.remaining).toBe(0);
    expect(afterQuestion(FROM_ACTIVITY, 99).questions.remaining).toBe(10);
  });

  test("the stored copy is updated, so a reload does not show a stale number", () => {
    const data = new Map<string, string>();
    const store: KeyValueStore = {
      getItem: (k) => data.get(k) ?? null,
      setItem: (k, v) => void data.set(k, v),
    };
    rememberAllowance("session-1", afterQuestion(FROM_ACTIVITY, 6), store);
    const saved = JSON.parse([...data.values()][0]);
    expect(saved.questions).toEqual({ allowance: 10, used: 4, remaining: 6 });
    expect(saved.gap_checks).toEqual(FROM_ACTIVITY.gapChecks);
  });
});
