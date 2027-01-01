import { draft } from "@/lib/copy";
import { refusalMessage } from "@/lib/questions/messages";

const REFUSALS: Record<string, string> = {
  allowance_spent: draft("You have used all of today's relevance checks. They come back tomorrow."),
  question_in_flight: draft(
    "A question, card or check of yours is still being written. Try again soon.",
  ),
  topic_text_empty: draft("Write what you are researching first, then check your papers."),
  paper_not_found: draft("One of those papers is no longer in your library."),
  paper_not_ready: draft("One of those papers isn't ready yet."),
  anonymous_not_allowed: draft("Checking papers needs a Google account."),
};

export function relevanceRefusal(code: string): string {
  return REFUSALS[code] ?? refusalMessage(code);
}

export const TOPIC_HELP = draft(
  "Say what you are researching, in a sentence or two. LitLens then says how well each paper fits it.",
);
export const EARLIER_TOPIC = draft("Checked against an earlier topic");
export const NOT_CHECKED_YET = draft("Not checked against your topic yet");
export const NOT_RELEVANT_HELP = draft(
  "Based on the passages LitLens read. It does not say the paper has no link to your topic.",
);

export function someNotChecked(count: number): string {
  return count === 1
    ? draft("One paper could not be checked this time. Try it again.")
    : draft(`${count} papers could not be checked this time. Try them again.`);
}
export function stoppedNote(done: number, total: number): string {
  return draft(`${done} of ${total} papers checked. The checks already made stay.`);
}
