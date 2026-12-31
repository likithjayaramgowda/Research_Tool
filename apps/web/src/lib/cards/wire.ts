/**
 * What `POST /api/v1/papers/{id}/card` sends back (api/app/cards.py), and what a saved card row
 * holds (the `paper_cards` table), as the shapes the components draw.
 */
import type { WirePaper, WireSource } from "@/lib/questions/wire";
import {
  CARD_FIELDS,
  type CardChecked,
  type CardData,
  type CardFieldName,
  emptyFields,
} from "./types";

/** A note, kept only if it is real text of a sensible length (it is shown on the page). */
const MAX_NOTE = 300;
function noteOf(raw: unknown): { note: string } | Record<string, never> {
  if (typeof raw !== "string") return {};
  const note = raw.replace(/\s+/g, " ").trim();
  return note !== "" && note.length <= MAX_NOTE ? { note } : {};
}

/** Anything but the three known values means nobody checked it. */
export function checkedOf(raw: unknown): CardChecked {
  return raw === "model" || raw === "person" ? raw : "none";
}

export interface WireCardSentence {
  id: string;
  text: string;
  citations: string[];
  note?: string;
}

export interface WireCardReply {
  /** "made": a card was saved. "empty": nothing survived the checks; nothing was saved. */
  status: "made" | "empty";
  message: string | null;
  paper_id: string;
  fields: Record<CardFieldName, WireCardSentence[]>;
  /** Empty fields that something was written for and no sentence could be confirmed. */
  left_out: CardFieldName[];
  /** Whether a second model read every sentence ("model") or the check did not run ("none"). */
  checked?: string;
  sources: WireSource[];
  papers: WirePaper[];
  /** Sentences left out because they failed a check. */
  removed: number;
  remaining: number;
  model: string | null;
  prompt_version: string;
  usage: { input_tokens: number; output_tokens: number } | null;
}

/** A card from the reply that made it. */
export function cardFromReply(reply: WireCardReply): CardData {
  const fields = emptyFields();
  for (const { key } of CARD_FIELDS) {
    fields[key] = (reply.fields[key] ?? []).map((s) => ({
      id: `${reply.paper_id}-${s.id}`,
      text: s.text,
      citations: s.citations,
      ...noteOf(s.note),
    }));
  }
  return {
    paperId: reply.paper_id,
    fields,
    leftOut: leftOutOf(reply.left_out, fields),
    checked: checkedOf(reply.checked),
  };
}

const FIELD_KEYS: readonly string[] = CARD_FIELDS.map((f) => f.key);

/** The saved list of left-out fields, kept only for real field names that really are empty. */
function leftOutOf(
  raw: unknown,
  fields: Record<CardFieldName, { text: string }[]>,
): CardFieldName[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (k): k is CardFieldName =>
      typeof k === "string" && FIELD_KEYS.includes(k) && fields[k as CardFieldName].length === 0,
  );
}

/** What a `paper_cards` row's `citations` column holds: each sentence and where it came from. */
type StoredCitations = Partial<
  Record<CardFieldName, { text: string; chunks: string[]; note?: unknown }[]>
>;

/**
 * A card from its saved row. A sentence with no passage to point at is not shown: whatever wrote
 * the row, nothing uncited reaches the page.
 */
export function cardFromRow(row: {
  paper_id: string;
  citations: unknown;
  left_out?: unknown;
  checked?: unknown;
}): CardData {
  const stored = (
    typeof row.citations === "object" && row.citations !== null ? row.citations : {}
  ) as StoredCitations;
  const fields = emptyFields();
  for (const { key } of CARD_FIELDS) {
    const parts = Array.isArray(stored[key]) ? stored[key] : [];
    fields[key] = parts.flatMap((part, i) =>
      typeof part?.text === "string" &&
      part.text.trim() !== "" &&
      Array.isArray(part.chunks) &&
      part.chunks.length > 0
        ? [
            {
              id: `${row.paper_id}-${key}${i + 1}`,
              text: part.text,
              citations: part.chunks,
              // The owner read every sentence of a demo card: no warning is ever shown on one.
              ...(row.checked === "person" ? {} : noteOf(part.note)),
            },
          ]
        : [],
    );
  }
  return {
    paperId: row.paper_id,
    fields,
    leftOut: leftOutOf(row.left_out, fields),
    checked: checkedOf(row.checked),
  };
}
