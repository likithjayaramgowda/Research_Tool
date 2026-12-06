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
  /** What the model said the papers do not cover. Its own field: never a claim, never cited. */
  not_covered?: string | null;
  sources_sent?: number;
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

/** The streamed draft without its `[2]` and `[1, 3]` markers: a draft is not yet checked, so it
 * is never shown with anything that looks like a citation. */
export function withoutMarkers(draft: string): string {
  // [2], [1, 3], and the 【2】 / ［2］ brackets some models write instead.
  return draft.replace(/\s*[[【［]\s*\d{1,3}(?:\s*[,，]\s*\d{1,3})*\s*[\]】］]/g, "");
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
