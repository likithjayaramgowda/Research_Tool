/** Relevance of a paper to the topic the student is researching (slice 3.2, R8). */

export type RelevanceLabel = "relevant" | "partly" | "not_relevant";

/** The word a reader sees. Never colour alone, and never yellow (D17: yellow is evidence). */
export const LABEL_WORDS: Record<RelevanceLabel, string> = {
  relevant: "Relevant",
  partly: "Partly",
  not_relevant: "Not relevant",
};

export interface Verdict {
  paperId: string;
  label: RelevanceLabel;
  /** One or two sentences. */
  reason: string;
  /** Chunk ids of the passages the reason rests on. */
  citations: string[];
  /** The topic text the paper was checked against. */
  topic: string;
}

/** The table spells the third value with a hyphen; the page uses underscores. */
export function labelFromStored(value: unknown): RelevanceLabel | null {
  if (value === "relevant" || value === "partly") return value;
  return value === "not-relevant" || value === "not_relevant" ? "not_relevant" : null;
}

/** A verdict is old when the topic text has changed (or been cleared) since it was made. */
export function isStale(verdict: Verdict, topic: string): boolean {
  return verdict.topic.trim() !== topic.trim();
}

/** One line of help under every "Not relevant": it says what was read, not what the paper is. */
export const NOT_RELEVANT_NOTE =
  "Based on the passages LitLens read. It does not say the paper has no link to your topic.";
