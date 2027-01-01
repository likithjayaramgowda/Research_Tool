/** Research gaps (slice 3.3): what the authors state, and what LitLens suggests. */

/** One thing an author says is limited, open or left for later: their own words, and a label. */
export interface StatedGap {
  quote: string;
  /** At most ten plain words. The only AI wording beside the authors' own. */
  label: string;
  /** The passage the quote is in, so a chip can open it. */
  chunk: string;
  page: number | null;
}

export interface PaperGaps {
  paperId: string;
  items: StatedGap[];
}

export interface IdeaQuote {
  paperId: string;
  quote: string;
  chunk: string;
}

export interface Idea {
  idea: string;
  why: string;
  quotes: IdeaQuote[];
}

export interface IdeaSet {
  ideas: Idea[];
  /** The ready papers the topic held when the ideas were made. */
  paperIds: string[];
}

/** Said under the heading of every idea, word for word (the owner's text). */
export const IDEAS_HEADING = "Ideas suggested by LitLens, not by the authors";
export const IDEAS_CAUTION =
  "Based only on the papers in this topic. Others may already have worked on this. Check before you rely on it.";
export const NO_STATED_GAPS = "No stated gaps in the passages LitLens read.";

/** Gap Check (slice 3.4) does not exist yet, so "Check this idea" stays hidden. */
export const GAP_CHECK_BUILT = false;

/** Ideas are based on an earlier set when papers were added or removed since. */
export function basedOnEarlierSet(ideas: IdeaSet, readyIds: readonly string[]): boolean {
  const now = [...readyIds].sort();
  const then = [...ideas.paperIds].sort();
  return now.length !== then.length || now.some((id, i) => id !== then[i]);
}

/** Papers the ideas can use: those with at least one stated gap. */
export function withGaps(all: ReadonlyMap<string, PaperGaps>): number {
  let n = 0;
  for (const g of all.values()) if (g.items.length > 0) n += 1;
  return n;
}

/** The fewest papers with stated gaps that ideas need (the API refuses fewer). */
export const MIN_PAPERS_FOR_IDEAS = 3;
