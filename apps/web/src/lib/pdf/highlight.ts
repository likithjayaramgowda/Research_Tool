/**
 * Where on a PDF page a cited passage is, so the viewer can highlight it (D17). Pure functions:
 * no browser, no PDF library, so they are easy to test.
 *
 * The rule is "never a wrong highlight". Two ways of finding the passage, in this order:
 *
 * 1. The boxes the parser stored with the chunk, but only if the text under them really is the
 *    passage. A box covers a whole paragraph, and a chunk often holds only part of one (chunks
 *    overlap), so an unchecked box would highlight words the answer never read.
 * 2. Matching the passage's words against the page's own text layer.
 *
 * If neither is convincing, nothing is highlighted: the viewer shows the page and the passage text.
 *
 * Positions are fractions of the page (0 to 1) from the TOP LEFT, as the parser stores them.
 * Relative imports only, so the test runner can load this file.
 */

export interface Rect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** One run of text in the page's text layer, and where it is drawn. */
export interface TextItem extends Rect {
  str: string;
}

/** A box the parser stored with a chunk (pages count from 1). */
export interface StoredBox extends Rect {
  page: number;
}

export interface PageText {
  page: number;
  items: TextItem[];
}

export type Method = "boxes" | "text" | "none";

export interface Located {
  method: Method;
  /** What to paint, by page number. Empty when nothing convincing was found. */
  rects: Map<number, Rect[]>;
}

/** Share of the boxed text that must be the passage's words before the boxes are believed. */
const BOX_PRECISION = 0.9;
/** Share of the passage that must be found on its pages, whichever way it was found. */
const MIN_COVERAGE = 0.5;
/** Characters that must agree to count as the same words inside a box already pointed at. */
const BOX_GRAM = 8;
/** The same, when searching: long enough that a common phrase elsewhere is not mistaken. */
const TEXT_GRAM = 20;
/** A matched run this long is the passage; shorter ones count only next to one. */
const ANCHOR = 60;
const NEAR = 80;
/** A text run is painted when at least this much of it matched. */
const ITEM_SHARE = 0.6;

/**
 * Only letters and digits, lower case. This is what makes matching survive line breaks,
 * hyphenation, ligatures ("ﬁ"), table separators and different spacing.
 */
export function normalise(text: string): string {
  return text
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, "");
}

function grams(text: string, size: number): Map<string, number[]> {
  const out = new Map<string, number[]>();
  for (let i = 0; i + size <= text.length; i++) {
    const gram = text.slice(i, i + size);
    const at = out.get(gram);
    if (at) at.push(i);
    else out.set(gram, [i]);
  }
  return out;
}

/** The page's text as one normalised string, remembering which item each character came from. */
function joined(items: TextItem[]) {
  let text = "";
  const owner: number[] = [];
  items.forEach((item, index) => {
    const part = normalise(item.str);
    text += part;
    for (let i = 0; i < part.length; i++) owner.push(index);
  });
  return { text, owner };
}

/** Which characters of `page` are part of a `size`-long stretch that is also in the passage. */
function covered(page: string, passage: Map<string, number[]>, size: number): boolean[] {
  const out = new Array<boolean>(page.length).fill(false);
  for (let i = 0; i + size <= page.length; i++) {
    if (passage.has(page.slice(i, i + size))) out.fill(true, i, i + size);
  }
  return out;
}

/** Drops short matched runs that stand alone: a shared phrase is not the passage. */
function keepAnchored(mask: boolean[]): boolean[] {
  const runs: [number, number][] = [];
  for (let i = 0; i < mask.length; i++) {
    if (!mask[i]) continue;
    let end = i;
    while (end < mask.length && mask[end]) end++;
    runs.push([i, end]);
    i = end;
  }
  const anchors = runs.filter(([a, b]) => b - a >= ANCHOR);
  const out = new Array<boolean>(mask.length).fill(false);
  for (const [a, b] of runs) {
    if (anchors.some(([x, y]) => a - y <= NEAR && x - b <= NEAR)) out.fill(true, a, b);
  }
  return out;
}

/** Marks the passage positions that the kept page characters account for. */
function markFound(
  found: boolean[],
  page: string,
  mask: boolean[],
  passage: Map<string, number[]>,
  size: number,
) {
  for (let i = 0; i + size <= page.length; i++) {
    if (!mask.slice(i, i + size).every(Boolean)) continue;
    for (const at of passage.get(page.slice(i, i + size)) ?? []) found.fill(true, at, at + size);
  }
}

const share = (mask: boolean[]) => (mask.length ? mask.filter(Boolean).length / mask.length : 0);

/** Joins rectangles on the same line that touch or nearly touch, so a line reads as one stripe. */
export function mergeLines(rects: Rect[]): Rect[] {
  const out: Rect[] = [];
  for (const rect of rects) {
    const last = out.at(-1);
    const sameLine =
      last &&
      Math.min(last.y1, rect.y1) - Math.max(last.y0, rect.y0) >
        0.5 * Math.min(last.y1 - last.y0, rect.y1 - rect.y0);
    // A gap wider than 2% of the page is another column, not a space between words.
    if (sameLine && rect.x0 - last.x1 < 0.02 && rect.x1 > last.x0 - 0.02) {
      last.x0 = Math.min(last.x0, rect.x0);
      last.x1 = Math.max(last.x1, rect.x1);
      last.y0 = Math.min(last.y0, rect.y0);
      last.y1 = Math.max(last.y1, rect.y1);
    } else {
      out.push({ x0: rect.x0, y0: rect.y0, x1: rect.x1, y1: rect.y1 });
    }
  }
  return out;
}

function inside(item: TextItem, boxes: Rect[]): boolean {
  const x = (item.x0 + item.x1) / 2;
  const y = (item.y0 + item.y1) / 2;
  // A little slack: the parser and the text layer measure glyphs slightly differently.
  const slack = 0.004;
  return boxes.some(
    (b) => x >= b.x0 - slack && x <= b.x1 + slack && y >= b.y0 - slack && y <= b.y1 + slack,
  );
}

function byBoxes(passage: string, pages: PageText[], boxes: StoredBox[]): Located {
  const none: Located = { method: "none", rects: new Map() };
  const index = grams(passage, BOX_GRAM);
  const found = new Array<boolean>(passage.length).fill(false);
  const rects = new Map<number, Rect[]>();
  let boxed = 0;
  let matched = 0;
  for (const { page, items } of pages) {
    const here = boxes.filter((b) => b.page === page);
    if (here.length === 0) continue;
    // Each box is judged on its own: one paragraph too many must not hide among right ones.
    for (const box of here) {
      const { text } = joined(items.filter((item) => inside(item, [box])));
      if (!text) return none;
      const mask = covered(text, index, BOX_GRAM);
      if (share(mask) < BOX_PRECISION) return none;
      markFound(found, text, mask, index, BOX_GRAM);
      boxed += text.length;
      matched += mask.filter(Boolean).length;
    }
    rects.set(
      page,
      here.map(({ x0, y0, x1, y1 }) => ({ x0, y0, x1, y1 })),
    );
  }
  if (!boxed || matched / boxed < BOX_PRECISION || share(found) < MIN_COVERAGE) return none;
  return { method: "boxes", rects };
}

function byText(passage: string, pages: PageText[], boxes: StoredBox[]): Located {
  const index = grams(passage, TEXT_GRAM);
  const found = new Array<boolean>(passage.length).fill(false);
  const rects = new Map<number, Rect[]>();
  for (const { page, items } of pages) {
    // Where boxes exist they narrow the search, even when they are too wide to paint.
    const here = boxes.filter((b) => b.page === page);
    if (boxes.length > 0 && here.length === 0) continue;
    const region = here.length ? items.filter((item) => inside(item, here)) : items;
    const { text, owner } = joined(region);
    const mask = keepAnchored(covered(text, index, TEXT_GRAM));
    markFound(found, text, mask, index, TEXT_GRAM);
    const hits = new Array<number>(region.length).fill(0);
    const sizes = new Array<number>(region.length).fill(0);
    owner.forEach((item, i) => {
      sizes[item]++;
      if (mask[i]) hits[item]++;
    });
    const painted = region.filter((_, i) => sizes[i] > 0 && hits[i] / sizes[i] >= ITEM_SHARE);
    if (painted.length) rects.set(page, mergeLines(painted));
  }
  if (share(found) < MIN_COVERAGE) return { method: "none", rects: new Map() };
  return { method: "text", rects };
}

/**
 * Finds `passage` on its pages. `pages` holds the text layer of every page the passage runs over,
 * and `boxes` what the parser stored for it (empty if none).
 */
export function locatePassage(passage: string, pages: PageText[], boxes: StoredBox[]): Located {
  const wanted = normalise(passage);
  // Too short to be sure of: a few words can sit anywhere on a page.
  if (wanted.length < ANCHOR) return { method: "none", rects: new Map() };
  const boxed = byBoxes(wanted, pages, boxes);
  if (boxed.method !== "none") return boxed;
  const matched = byText(wanted, pages, boxes);
  if (matched.method !== "none" || boxes.length === 0) return matched;
  // The boxes led nowhere (they may belong to another version of the file): search whole pages.
  return byText(wanted, pages, []);
}
