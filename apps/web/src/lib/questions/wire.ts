/**
 * What `POST /api/v1/questions` sends back (api/app/questions.py), and how it becomes the shapes
 * the components already use (`Paper`, `Passage`, `AnswerData`).
 *
 * Nothing is invented on the way: a value the API did not send stays missing, and the reference
 * list shows it as a marked gap (D20, D33).
 */
import type { AnswerData, Author, Paper, Passage } from "@/lib/types";

export type AnswerStatus = "answered" | "no_evidence" | "unverified";

export interface WirePaper {
  id: string;
  title: string | null;
  authors: { family?: string; given?: string; full?: string }[] | null;
  year: number | null;
  journal: string | null;
  volume: string | null;
  issue: string | null;
  page_range: string | null;
  doi: string | null;
  publisher: string | null;
  page_count: number | null;
  /** Absent in answers served before the column existed. */
  arxiv_id?: string | null;
}

export interface WireSource {
  chunk_id: string;
  paper_id: string;
  page_start: number;
  page_end: number;
  section: string | null;
  text: string;
}

export interface WireSentence {
  id: string;
  text: string;
  /** Chunk ids. Every sentence has at least one: there is no uncited sentence. */
  citations: string[];
}

export interface WireAnswer {
  status: AnswerStatus;
  message: string | null;
  question: string;
  sentences: WireSentence[];
  sources: WireSource[];
  papers: WirePaper[];
  /** Sentences left out because they could not be checked against the sources. */
  removed: number;
  /** What the model said was missing from the passages. Its own field: never a claim or cited. */
  not_covered?: string | null;
  sources_sent?: number;
  /** Papers named with @ that had nothing close enough to the question, so were left out. */
  nothing_relevant_in?: { id: string; title: string | null }[];
  remaining: number | null;
  precomputed?: boolean;
  model: string | null;
  prompt_version: string | null;
  usage: { input_tokens: number; output_tokens: number } | null;
  timing: Record<string, number | null>;
}

/** One line of the stream. */
export type WireEvent =
  | { type: "start"; remaining: number | null }
  | { type: "delta"; text: string }
  | { type: "final"; answer: WireAnswer }
  | { type: "error"; code: string; message?: string };

const TYPES = new Set(["start", "delta", "final", "error"]);

/** A parsed stream line, or null if it is not one we understand (ignored, never trusted). */
export function parseEvent(line: string): WireEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(line);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  const event = value as { type?: unknown };
  if (typeof event.type !== "string" || !TYPES.has(event.type)) return null;
  return value as WireEvent;
}

/**
 * Splits a stream of text chunks into lines, however the network cut it up: a line can arrive in
 * several pieces, and several lines can arrive in one. Returns the complete lines and what is
 * left over (an unfinished line), to be put in front of the next chunk.
 */
export function splitLines(buffer: string): { lines: string[]; rest: string } {
  const parts = buffer.split("\n");
  const rest = parts.pop() ?? "";
  return { lines: parts.filter((line) => line.trim() !== ""), rest };
}

// The "not covered" tag as the API's checker finds it (verify.py): at the start of a line in any
// case, elsewhere only in capitals; markdown stars and a missing colon count too.
const NOT_COVERED = new RegExp(
  [
    "^[ \\t]*(?:[-*•#>_]+[ \\t]*)?[Nn][Oo][Tt][ \\t]+[Cc][Oo][Vv][Ee][Rr][Ee][Dd][ \\t]*[*_]*[ \\t]*:",
    "(?<![A-Za-z])[*_]{0,2}NOT[ \\t]+COVERED[ \\t]*[*_]{0,2}[ \\t]*:",
    "^[ \\t*_#]*NOT COVERED[ \\t*_]*$",
  ].join("|"),
  "m",
);
const TAG = "NOT COVERED:";

/** Where a tag that has only half arrived begins ("...errors. NOT COV"), else the text's end. */
function halfTagStart(draft: string): number {
  const lineStart = draft.lastIndexOf("\n") + 1;
  for (let i = lineStart; i < draft.length; i++) {
    if (i > lineStart && /[A-Za-z]/.test(draft[i - 1])) continue;
    const tail = draft
      .slice(i)
      .replace(/[*_]/g, "")
      .replace(/[ \t]+/g, " ");
    const opensLine = /^[ \t\-*•#>_]*$/.test(draft.slice(lineStart, i));
    if (tail && TAG.startsWith(opensLine ? tail.toUpperCase() : tail)) return i;
  }
  return draft.length;
}

/**
 * What may be shown of the streamed draft. It is not yet checked, so it carries nothing that looks
 * like a citation (`[2]`, `[1, 3]`, `【8†L1-L4】`) and never the "NOT COVERED:" line, whole or half
 * arrived: only a refusal shows that note, in its own place.
 */
export function visibleDraft(draft: string): string {
  const tag = NOT_COVERED.exec(draft);
  const body = draft.slice(0, tag ? tag.index : halfTagStart(draft));
  return (
    body
      .replace(/\s*\[\s*\d{1,3}(?:\s*,\s*\d{1,3})*\s*\]/g, "")
      // Some models' own brackets, whatever is inside them.
      .replace(/\s*[【［][^】］]*[】］]/g, "")
      // A marker that has only half arrived.
      .replace(/\s*(?:\[[\d,\s]*|[【［][^】］]*)$/, "")
      .replace(/[\s*_#]+$/, "")
  );
}

function text(value: string | null | undefined): string | undefined {
  return value && value.trim() !== "" ? value : undefined;
}

export function toPaper(wire: WirePaper): Paper {
  const authors: Author[] = (wire.authors ?? []).flatMap((a) =>
    a.family || a.full
      ? [{ family: a.family ?? "", given: a.given ?? "", ...(a.full ? { full: a.full } : {}) }]
      : [],
  );
  return {
    id: wire.id,
    title: text(wire.title) ?? "",
    authors,
    year: wire.year ?? undefined,
    journal: text(wire.journal),
    volume: text(wire.volume),
    issue: text(wire.issue),
    articlePages: text(wire.page_range),
    publisher: text(wire.publisher),
    arxivId: text(wire.arxiv_id),
    pageCount: wire.page_count ?? 0,
    status: "ready",
  };
}

export function toPassage(wire: WireSource): Passage {
  return {
    id: wire.chunk_id,
    paperId: wire.paper_id,
    page: wire.page_start,
    pageEnd: wire.page_end > wire.page_start ? wire.page_end : undefined,
    text: wire.text,
  };
}

/** The answer the existing components draw. `turn` keeps sentence ids unique across answers. */
export function toAnswerData(turn: string, wire: WireAnswer): AnswerData {
  return {
    id: turn,
    question: wire.question,
    removed: wire.removed,
    sentences: wire.sentences.map((s) => ({
      id: `${turn}-${s.id}`,
      text: s.text,
      citations: s.citations,
    })),
  };
}
