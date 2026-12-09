import type { SupabaseClient } from "@supabase/supabase-js";
import { expect, test } from "@playwright/test";

import {
  type PageText,
  type TextItem,
  locatePassage,
  mergeLines,
  normalise,
} from "../src/lib/pdf/highlight";
import { textItems } from "../src/lib/pdf/items";
import {
  SourceError,
  URL_SECONDS,
  fileCache,
  readBoxes,
  readPaperFile,
  toBoxes,
} from "../src/lib/pdf/source";

// Where a passage is on a page, and how the file is fetched. No browser and no PDF library.

const PASSAGE_LINES = [
  "Sampled responses are likely to be similar and to contain consistent facts",
  "whenever the model has been trained on the concept it is asked about, while",
  "hallucinated facts diverge between samples and may contradict one another.",
];
const OTHER_LINES = [
  "The corpus was gathered from public sources over a period of eleven months",
  "and every document was checked by two annotators before it entered the set,",
  "with disagreements settled by a third reader who had not seen either label.",
];
const PASSAGE = PASSAGE_LINES.join(" ");

/** Lines down a page, one run each, 0.02 apart. */
const lines = (texts: string[], top: number, x0 = 0.1, x1 = 0.9): TextItem[] =>
  texts.map((str, i) => ({ str, x0, x1, y0: top + i * 0.02, y1: top + i * 0.02 + 0.015 }));

const page = (items: TextItem[], number = 3): PageText => ({ page: number, items });
const PAGE = page([...lines(OTHER_LINES, 0.1), ...lines(PASSAGE_LINES, 0.4)]);
const box = (y0: number, y1: number, number = 3) => ({
  page: number,
  x0: 0.09,
  y0,
  x1: 0.91,
  y1,
});

test.describe("locatePassage", () => {
  test("uses the stored boxes when the text under them is the passage", () => {
    const found = locatePassage(PASSAGE, [PAGE], [box(0.39, 0.46)]);
    expect(found.method).toBe("boxes");
    expect(found.rects.get(3)).toEqual([{ x0: 0.09, y0: 0.39, x1: 0.91, y1: 0.46 }]);
  });

  test("a box with other words in it is not painted: the passage's own lines are", () => {
    // One box around both paragraphs, as an overlapping chunk would store.
    const found = locatePassage(PASSAGE, [PAGE], [box(0.09, 0.46)]);
    expect(found.method).toBe("text");
    const rects = found.rects.get(3)!;
    expect(rects).toHaveLength(3);
    for (const r of rects) expect(r.y0).toBeGreaterThanOrEqual(0.4);
  });

  test("one wrong box beside a right one is enough to distrust the boxes", () => {
    const found = locatePassage(PASSAGE, [PAGE], [box(0.39, 0.46), box(0.09, 0.16)]);
    expect(found.method).toBe("text");
    for (const r of found.rects.get(3)!) expect(r.y0).toBeGreaterThanOrEqual(0.4);
  });

  test("boxes that point at the wrong place are ignored and the page is searched", () => {
    const found = locatePassage(PASSAGE, [PAGE], [box(0.09, 0.16)]);
    expect(found.method).toBe("text");
    for (const r of found.rects.get(3)!) expect(r.y0).toBeGreaterThanOrEqual(0.4);
  });

  test("matches the words when there are no boxes", () => {
    const found = locatePassage(PASSAGE, [PAGE], []);
    expect(found.method).toBe("text");
    expect(found.rects.get(3)).toHaveLength(3);
  });

  test("survives line-end hyphens, ligatures and table separators", () => {
    const broken = [
      "Sampled responses are likely to be simi-",
      "lar and to contain consistent facts whenever the model has been trained on",
      "the concept it is asked about, | while hallucinated facts diverge between",
      "samples and may contradict one another.",
    ];
    expect(locatePassage(PASSAGE, [page(lines(broken, 0.4))], []).method).toBe("text");
    expect(normalise("Efﬁcient | RE-sults\n2")).toBe("efficientresults2");
  });

  test("highlights nothing on a page that does not hold the passage", () => {
    const found = locatePassage(PASSAGE, [page(lines(OTHER_LINES, 0.1))], [box(0.09, 0.16)]);
    expect(found).toEqual({ method: "none", rects: new Map() });
  });

  test("highlights nothing when only a small part of the passage is there", () => {
    const long = `${PASSAGE} ${"Entirely different words that no page here contains at all. ".repeat(4)}`;
    expect(locatePassage(long, [PAGE], []).method).toBe("none");
  });

  test("a shared phrase elsewhere on the page is not painted", () => {
    // 22 characters of the passage, standing alone as a whole line of its own.
    const found = locatePassage(
      PASSAGE,
      [
        page([
          ...lines(["contain consistent facts"], 0.05),
          ...lines(OTHER_LINES, 0.1),
          ...lines(PASSAGE_LINES, 0.4),
        ]),
      ],
      [],
    );
    expect(found.method).toBe("text");
    for (const r of found.rects.get(3)!) expect(r.y0).toBeGreaterThanOrEqual(0.4);
  });

  test("a sentence repeated elsewhere on the page is not painted when boxes narrow the search", () => {
    // The abstract's first line is repeated in the conclusion. The box is too wide to paint,
    // but it still says where to look.
    const repeated = page([
      ...lines(OTHER_LINES, 0.1),
      ...lines(PASSAGE_LINES, 0.4),
      ...lines(PASSAGE_LINES.slice(0, 1), 0.8),
    ]);
    const found = locatePassage(PASSAGE, [repeated], [box(0.09, 0.46)]);
    expect(found.method).toBe("text");
    for (const r of found.rects.get(3)!) expect(r.y1).toBeLessThan(0.5);
  });

  test("a stored box over nothing readable is not trusted", () => {
    const found = locatePassage(PASSAGE, [PAGE], [box(0.39, 0.46), box(0.7, 0.8)]);
    expect(found.method).toBe("text");
    for (const r of found.rects.get(3)!) expect(r.y0).toBeLessThan(0.5);
  });

  test("a tiny wrong box among right ones is still found out", () => {
    // 13 characters of 223: the boxes as a whole are 94% right, but this one is not.
    const small = page([...PAGE.items, ...lines(["Table 3 results"], 0.7, 0.1, 0.3)]);
    const tiny = { page: 3, x0: 0.09, y0: 0.69, x1: 0.31, y1: 0.72 };
    const found = locatePassage(PASSAGE, [small], [box(0.39, 0.46), tiny]);
    expect(found.method).toBe("text");
    for (const r of found.rects.get(3)!) expect(r.y1).toBeLessThan(0.5);
  });

  test("a page the boxes do not mention is not searched", () => {
    // The passage's words are on page 4 too, but the parser put no box there.
    const pages = [PAGE, page(lines(PASSAGE_LINES, 0.4), 4)];
    const found = locatePassage(PASSAGE, pages, [box(0.09, 0.46, 3)]);
    expect([...found.rects.keys()]).toEqual([3]);
  });

  test("a short caption is highlighted when its box is exactly right", () => {
    const caption = "Figure 1: A caption under a figure.";
    const found = locatePassage(caption, [page(lines([caption], 0.6))], [box(0.59, 0.62)]);
    expect(found.method).toBe("boxes");
  });

  test("a few words are never found by searching: they could be anywhere", () => {
    expect(locatePassage("Sampled responses are likely", [PAGE], []).method).toBe("none");
  });

  test("a passage over two pages is painted on both", () => {
    const pages = [
      page(lines(PASSAGE_LINES.slice(0, 2), 0.8), 3),
      page(lines(PASSAGE_LINES.slice(2), 0.1), 4),
    ];
    const found = locatePassage(PASSAGE, pages, [box(0.79, 0.84, 3), box(0.09, 0.12, 4)]);
    expect(found.method).toBe("boxes");
    expect([...found.rects.keys()]).toEqual([3, 4]);
  });
});

test("mergeLines joins runs on a line and leaves columns apart", () => {
  const at = (x0: number, x1: number, y0 = 0.1) => ({ x0, x1, y0, y1: y0 + 0.01 });
  expect(mergeLines([at(0.1, 0.2), at(0.205, 0.3)])).toEqual([at(0.1, 0.3)]);
  expect(mergeLines([at(0.1, 0.4), at(0.55, 0.9)])).toHaveLength(2);
  expect(mergeLines([at(0.1, 0.4), at(0.1, 0.4, 0.2)])).toHaveLength(2);
});

test("textItems gives fractions from the top left and skips sideways and empty runs", () => {
  // A 100 by 200 page: PDF's origin is bottom left, so the viewport flips it.
  const viewport = { width: 100, height: 200, transform: [1, 0, 0, -1, 0, 200] };
  const items = textItems(
    [
      { str: "word", transform: [10, 0, 0, 10, 20, 150], width: 30 },
      { str: "stamp", transform: [0, 10, -10, 0, 5, 50], width: 80 },
      { str: "  ", transform: [10, 0, 0, 10, 0, 0], width: 1 },
      {},
    ],
    viewport,
  );
  expect(items).toEqual([{ str: "word", x0: 0.2, x1: 0.5, y0: 0.2075, y1: 0.2625 }]);
});

test("toBoxes keeps only whole, sensible boxes", () => {
  const good = { page: 2, x0: 0.1, y0: 0.2, x1: 0.3, y1: 0.4 };
  const bad = [
    { ...good, page: 1.5 },
    { ...good, x0: -0.1 },
    { ...good, y1: 2 },
    { ...good, x1: 0.1 },
    { ...good, y1: 0.1 },
    { ...good, x1: "0.3" },
    null,
  ];
  expect(toBoxes([good, ...bad])).toEqual([good]);
  expect(toBoxes("nonsense")).toEqual([]);
});

/** Just enough of the Supabase client: one table read and one signed URL. */
function client(
  row: object | null,
  { rowError = false, signError = false }: { rowError?: boolean; signError?: boolean } = {},
) {
  const calls: unknown[] = [];
  const fake = {
    from: (table: string) => ({
      select: (columns: string) => ({
        eq: (column: string, value: string) => ({
          maybeSingle: async () => {
            calls.push([table, columns, column, value]);
            return { data: row, error: rowError ? new Error("x") : null };
          },
        }),
      }),
    }),
    storage: {
      from: (bucket: string) => ({
        createSignedUrl: async (path: string, seconds: number) => {
          calls.push([bucket, path, seconds]);
          return signError
            ? { data: null, error: new Error("refused") }
            : { data: { signedUrl: "https://signed.example/file" }, error: null };
        },
      }),
    },
  };
  return { client: fake as unknown as SupabaseClient, calls };
}

const ROW = { title: null, original_filename: "a.pdf", storage_path: "u1/p1.pdf" };
const serves = (status: number) =>
  (async () => new Response(new Uint8Array([1, 2]), { status })) as typeof fetch;
const code = (promise: Promise<unknown>) =>
  promise.then(
    () => "resolved",
    (error) => (error instanceof SourceError ? error.code : "other"),
  );

test.describe("readPaperFile", () => {
  test("signs the paper's own path for a short time and downloads it", async () => {
    const { client: supabase, calls } = client(ROW);
    const file = await readPaperFile(supabase, "p1", serves(200));
    expect(file).toEqual({ title: "a.pdf", data: new Uint8Array([1, 2]) });
    expect(calls).toEqual([
      ["papers", "title, original_filename, storage_path", "id", "p1"],
      ["papers", "u1/p1.pdf", URL_SECONDS],
    ]);
    expect(URL_SECONDS).toBeLessThanOrEqual(60);
  });

  test("a paper the visitor cannot see is never signed", async () => {
    const { client: supabase, calls } = client(null);
    expect(await code(readPaperFile(supabase, "p1", serves(200)))).toBe("not_found");
    expect(calls).toHaveLength(1);
  });

  test("says what went wrong", async () => {
    const read = (c: ReturnType<typeof client>, status = 200) =>
      code(readPaperFile(c.client, "p1", serves(status)));
    expect(await read(client(ROW, { rowError: true }))).toBe("unavailable");
    expect(await read(client(ROW, { signError: true }))).toBe("not_found");
    expect(await read(client(ROW), 500)).toBe("unavailable");
    const offline = (async () => {
      throw new TypeError("offline");
    }) as typeof fetch;
    expect(await code(readPaperFile(client(ROW).client, "p1", offline))).toBe("unavailable");
  });
});

test("readBoxes gives the stored boxes, or none", async () => {
  const stored = [{ page: 1, x0: 0, y0: 0, x1: 1, y1: 1 }];
  expect(await readBoxes(client({ bboxes: stored }).client, "c1")).toEqual(stored);
  expect(await readBoxes(client(null).client, "c1")).toEqual([]);
  expect(await readBoxes(client({ bboxes: stored }, { rowError: true }).client, "c1")).toEqual([]);
});

test("fileCache downloads once per visitor and paper, keeps few, and retries failures", async () => {
  const asked: string[] = [];
  let fail = false;
  const get = fileCache(async (id) => {
    asked.push(id);
    if (fail) throw new SourceError("unavailable");
    return { title: id, data: new Uint8Array() };
  }, 2);
  await get("u1", "a");
  await get("u1", "a");
  expect(asked).toEqual(["a"]);
  await get("u2", "a"); // another visitor never gets the first one's copy
  expect(asked).toEqual(["a", "a"]);
  await get("u1", "b"); // pushes out the oldest
  await get("u1", "a");
  expect(asked).toEqual(["a", "a", "b", "a"]);
  fail = true;
  await expect(get("u1", "c")).rejects.toThrow();
  fail = false;
  await get("u1", "c");
  expect(asked.slice(-2)).toEqual(["c", "c"]);
});
