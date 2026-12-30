import { expect, test } from "@playwright/test";

import {
  FindError,
  errorCodeOf,
  findApi,
  findMessage,
  foundFrom,
  foundPaper,
  licenceLabel,
  safeSourceLink,
  toFindError,
} from "../src/lib/find/api";

const RESULT = {
  id: "openalex:W1",
  title: "A paper",
  authors: ["Ann", 7],
  year: 2020,
  abstract: "About.",
  venue: "J",
  doi: "10.1/x",
  arxiv_id: null,
  source_link: "https://openalex.org/W1",
  in_topic: false,
  can_add: true,
  licence: "cc-by",
  found_at: ["openalex", "nowhere"],
};

test.describe("find papers: reading the API's answer", () => {
  test("a result is read field by field and anything odd is dropped", () => {
    const r = foundPaper(RESULT);
    expect(r).toMatchObject({ id: "openalex:W1", authors: ["Ann"], canAdd: true, year: 2020 });
    expect(r?.foundAt).toEqual(["openalex"]);
    expect(foundPaper(null)).toBeNull();
    expect(foundPaper({ ...RESULT, id: "" })).toBeNull();
    expect(foundPaper({ ...RESULT, title: "", year: "2020" })).toMatchObject({
      title: null,
      year: null,
    });
  });

  test("the add button needs a licence the page knows, whatever can_add says", () => {
    expect(foundPaper({ ...RESULT, licence: "cc-by-nc" })?.canAdd).toBe(false);
    expect(foundPaper({ ...RESULT, licence: null })?.canAdd).toBe(false);
    expect(foundPaper({ ...RESULT, can_add: false })?.canAdd).toBe(false);
    expect(licenceLabel("cc-by")).toBe("CC BY");
    expect(licenceLabel("cc-by-sa")).toBe("CC BY-SA");
    expect(licenceLabel("cc0")).toBe("CC0");
    expect(licenceLabel("cc-by-nd")).toBeNull();
  });

  test("only pages on the three sources are linked", () => {
    expect(safeSourceLink("https://openalex.org/W1")).toBe("https://openalex.org/W1");
    expect(safeSourceLink("https://arxiv.org/abs/2001.00001")).not.toBeNull();
    expect(safeSourceLink("https://www.semanticscholar.org/paper/abc")).not.toBeNull();
    expect(safeSourceLink("https://evil.example/https://openalex.org/")).toBeNull();
    expect(safeSourceLink("javascript:alert(1)")).toBeNull();
    expect(safeSourceLink("https://openalex.org/W1 onclick=x")).toBeNull();
    expect(safeSourceLink(5)).toBeNull();
    expect(foundPaper({ ...RESULT, source_link: "http://openalex.org/W1" })?.sourceLink).toBeNull();
  });

  test("a whole answer needs a known source and a list of results", () => {
    const body = { results: [RESULT, "junk"], answered_by: "arxiv", fell_back: true };
    expect(foundFrom(body)).toMatchObject({ answeredBy: "arxiv", fellBack: true, cached: false });
    expect(foundFrom(body)?.results).toHaveLength(1);
    expect(foundFrom({ ...body, answered_by: "google" })).toBeNull();
    expect(foundFrom({ answered_by: "arxiv" })).toBeNull();
    expect(foundFrom("x")).toBeNull();
  });

  test("each refusal code has its own sentence, and unknown ones fall back safely", () => {
    expect(errorCodeOf(429, { detail: { code: "searches_spent" } })).toBe("searches_spent");
    expect(errorCodeOf(502, { detail: { code: "sources_unavailable" } })).toBe(
      "sources_unavailable",
    );
    expect(errorCodeOf(401, null)).toBe("not_signed_in");
    expect(errorCodeOf(500, { detail: { code: "__proto__" } })).toBe("supabase_unavailable");
    expect(findMessage("sources_unavailable")).toContain("None of the paper sources");
    expect(toFindError(new Error("x")).code).toBe("network");
    expect(toFindError(new FindError("result_unknown")).code).toBe("result_unknown");
  });
});

function answering(status: number, body: unknown, seen: { url?: string; init?: RequestInit }) {
  return async (url: string | URL | Request, init?: RequestInit) => {
    seen.url = String(url);
    seen.init = init;
    return new Response(JSON.stringify(body), { status });
  };
}

test.describe("find papers: the calls", () => {
  test.afterEach(() => {
    // restore the real fetch for other tests in this worker
    delete (globalThis as { fetch?: unknown }).fetch;
  });

  test("a search sends the words and the topic as query parameters, with the token", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    globalThis.fetch = answering(
      200,
      { results: [RESULT], answered_by: "openalex", searches_left: 4 },
      seen,
    ) as typeof fetch;
    const found = await findApi(async () => "tok").search("rag & more", "t1");
    expect(seen.url).toBe("/api/v1/papers/search?q=rag+%26+more&topic=t1");
    expect((seen.init?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
    expect(found.searchesLeft).toBe(4);
  });

  test("the open-licence switch adds only_open to the search address, and only when on", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    globalThis.fetch = answering(
      200,
      { results: [], answered_by: "openalex", searches_left: 4 },
      seen,
    ) as typeof fetch;
    await findApi(async () => "tok").search("rag", "t1", true);
    expect(seen.url).toBe("/api/v1/papers/search?q=rag&topic=t1&only_open=true");
    await findApi(async () => "tok").search("rag", undefined, false);
    expect(seen.url).toBe("/api/v1/papers/search?q=rag");
  });

  test("adding sends only the result id and the topic, never an address", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    globalThis.fetch = answering(201, {}, seen) as typeof fetch;
    await findApi(async () => "tok").add("openalex:W1", "t1");
    expect(seen.url).toBe("/api/v1/papers/add");
    expect(JSON.parse(String(seen.init?.body))).toEqual({
      result_id: "openalex:W1",
      topic_id: "t1",
    });
  });

  test("a refusal becomes a FindError with the API's code", async () => {
    globalThis.fetch = answering(
      409,
      { detail: { code: "cannot_add_licence" } },
      {},
    ) as typeof fetch;
    await expect(findApi(async () => "tok").add("openalex:W1")).rejects.toMatchObject({
      code: "cannot_add_licence",
    });
  });

  test("no session, a dropped network and an odd answer each have a code", async () => {
    await expect(findApi(async () => null).search("abc")).rejects.toMatchObject({
      code: "not_signed_in",
    });
    globalThis.fetch = (async () => {
      throw new TypeError("offline");
    }) as typeof fetch;
    await expect(findApi(async () => "t").search("abc")).rejects.toMatchObject({
      code: "network",
    });
    globalThis.fetch = answering(200, { nonsense: true }, {}) as typeof fetch;
    await expect(findApi(async () => "t").search("abc")).rejects.toMatchObject({
      code: "supabase_unavailable",
    });
  });

  test("similar papers are available only if the server says so", async () => {
    globalThis.fetch = answering(200, { available: true }, {}) as typeof fetch;
    expect(await findApi(async () => "t").similarAvailable()).toBe(true);
    globalThis.fetch = answering(200, { available: false }, {}) as typeof fetch;
    expect(await findApi(async () => "t").similarAvailable()).toBe(false);
    globalThis.fetch = answering(500, null, {}) as typeof fetch;
    expect(await findApi(async () => "t").similarAvailable()).toBe(false);
  });

  test("arXiv's own licence is asked for by arXiv id and read strictly", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    globalThis.fetch = answering(200, { can_add: true, licence: "cc-by" }, seen) as typeof fetch;
    expect(await findApi(async () => "t").checkLicence("2001.00001")).toEqual({
      canAdd: true,
      licence: "cc-by",
    });
    expect(seen.url).toBe("/api/v1/papers/check-licence?result=arxiv%3A2001.00001");
    globalThis.fetch = answering(
      200,
      { can_add: true, licence: "arxiv-nonexclusive" },
      {},
    ) as typeof fetch;
    expect((await findApi(async () => "t").checkLicence("2001.00001")).canAdd).toBe(false);
    globalThis.fetch = answering(200, { can_add: false, licence: "cc-by" }, {}) as typeof fetch;
    expect((await findApi(async () => "t").checkLicence("2001.00001")).canAdd).toBe(false);
  });

  test("a paper is checked only if it is on arXiv", () => {
    const body = { ...RESULT, check_licence: true, arxiv_id: "2001.00001", can_add: false };
    expect(foundPaper(body)?.checkLicence).toBe(true);
    expect(foundPaper({ ...body, arxiv_id: null })?.checkLicence).toBe(false);
    expect(foundPaper({ ...body, check_licence: "yes" })?.checkLicence).toBe(false);
  });
});
