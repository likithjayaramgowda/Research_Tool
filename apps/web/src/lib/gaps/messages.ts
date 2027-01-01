import { draft } from "@/lib/copy";
import { refusalMessage } from "@/lib/questions/messages";

const REFUSALS: Record<string, string> = {
  allowance_spent: draft("You have used all of today's gap searches. They come back tomorrow."),
  question_in_flight: draft(
    "A question, card or check of yours is still being written. Try again soon.",
  ),
  not_enough_gaps: draft(
    "Ideas need the stated gaps of at least 3 papers. Find those of more papers first.",
  ),
  paper_not_found: draft("That paper is no longer in your library."),
  paper_not_ready: draft("That paper isn't ready yet."),
  anonymous_not_allowed: draft("Finding gaps needs a Google account."),
};

export function gapsRefusal(code: string): string {
  return REFUSALS[code] ?? refusalMessage(code);
}

export const STATED_HELP = draft(
  "What the authors of each paper say is limited, open or left for later, in their own words.",
);
export const EARLIER_SET = draft("Based on an earlier set of papers in this topic.");
export const NO_IDEAS_MADE = draft(
  "LitLens could not make an idea from these quotes that passed its checks.",
);
