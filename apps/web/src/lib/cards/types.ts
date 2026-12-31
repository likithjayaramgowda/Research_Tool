/** Paper cards (slice 3.1, D43): five cited fields about one paper. */

export const CARD_FIELDS = [
  { key: "question", label: "Question" },
  { key: "method", label: "Method" },
  { key: "data", label: "Data" },
  { key: "findings", label: "Findings" },
  { key: "limitations", label: "Limitations" },
] as const;

export type CardFieldName = (typeof CARD_FIELDS)[number]["key"];

/** One sentence of a field and the ids of the passages it rests on. There is no uncited one. */
export interface CardSentenceData {
  id: string;
  text: string;
  /** Passage (chunk) ids. */
  citations: string[];
  /** The second reader's doubt, one line. The sentence stays: it is a warning (ADR 0029). */
  note?: string;
}

/**
 * Who checked a card besides the model that wrote it: nobody ("none"), a second model ("model"),
 * or the owner, for the demo's cards ("person").
 */
export type CardChecked = "none" | "model" | "person";

/** A paper's card. A field with no sentences is empty: the passages did not support one. */
export interface CardData {
  paperId: string;
  fields: Record<CardFieldName, CardSentenceData[]>;
  /** Empty fields that had something written which no check could confirm (see LEFT_OUT). */
  leftOut: CardFieldName[];
  checked: CardChecked;
}

/** Said in place of a field the passages did not support. Never filled in with a guess (D20). */
export const NOT_FOUND = "Not found in the passages LitLens read.";

/**
 * Said in place of a field something was written for and a check took out. Not "not found": the
 * paper is not necessarily silent, LitLens just could not confirm what was said.
 */
export const LEFT_OUT = "Left out: LitLens could not confirm it in the passages.";

export function emptyFields(): Record<CardFieldName, CardSentenceData[]> {
  return { question: [], method: [], data: [], findings: [], limitations: [] };
}

/** Does the card say anything at all? */
export function hasText(card: CardData): boolean {
  return CARD_FIELDS.some(({ key }) => card.fields[key].length > 0);
}
