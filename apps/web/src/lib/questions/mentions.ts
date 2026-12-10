/**
 * @-mentions in the question box (D37): the text side of the picker. Which "@..." is being typed,
 * which papers it matches, and what the box holds once one is chosen.
 */
import { mentionName } from "@/lib/citation";

/** The most papers one question can name (api: litlens_core MAX_MENTIONED_PAPERS). */
export const MAX_MENTIONS = 5;

/** A paper that can be named: ready, and in the library being asked. */
export interface MentionPaper {
  id: string;
  title: string;
}

/** The "@..." the cursor is at the end of: where it starts, and what was typed after the "@". */
export interface ActiveMention {
  start: number;
  query: string;
}

/** The longest stretch after an "@" still read as the name of a paper. */
const MAX_QUERY = 40;

/**
 * An "@" counts only at the start of the text or after a space or bracket, so an email address
 * does not open the picker.
 */
export function activeMention(text: string, caret: number): ActiveMention | null {
  const before = text.slice(0, caret);
  const start = before.lastIndexOf("@");
  if (start < 0 || (start > 0 && !/[\s([{"']/.test(before[start - 1]))) return null;
  const query = before.slice(start + 1);
  if (query.length > MAX_QUERY || /^\s|\n/.test(query)) return null;
  return { start, query };
}

/** The papers not yet chosen whose title contains what was typed. */
export function matchingPapers(
  papers: MentionPaper[],
  query: string,
  chosen: MentionPaper[],
): MentionPaper[] {
  const wanted = query.trim().toLowerCase();
  const taken = new Set(chosen.map((p) => p.id));
  return papers.filter((p) => !taken.has(p.id) && p.title.toLowerCase().includes(wanted));
}

/**
 * The box after choosing a paper: the "@..." becomes the paper's short name, so the question still
 * reads as a sentence ("How does ARES differ from RAGChecker?"). The chip, not these words, is
 * what narrows the search.
 */
export function insertName(
  text: string,
  mention: ActiveMention,
  title: string,
): { text: string; caret: number } {
  const name = mentionName(title).replace(/…$/, "");
  const after = text.slice(mention.start + 1 + mention.query.length).replace(/^ /, "");
  const head = `${text.slice(0, mention.start)}${name} `;
  return { text: head + after, caret: head.length };
}
