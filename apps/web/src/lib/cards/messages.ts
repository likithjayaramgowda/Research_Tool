import { draft } from "@/lib/copy";
import { refusalMessage } from "@/lib/questions/messages";

/** How a failed card is worded. The codes are the API's (api/app/errors.py). */
const CARD_REFUSALS: Record<string, string> = {
  allowance_spent: draft("You have used all of today's cards. They come back tomorrow."),
  question_in_flight: draft("A question or card of yours is still being written. Try again soon."),
  paper_not_found: draft("That paper is no longer in your library."),
  paper_not_ready: draft("That paper isn't ready yet."),
  anonymous_not_allowed: draft("Making cards needs a Google account."),
};

export function cardRefusal(code: string): string {
  return CARD_REFUSALS[code] ?? refusalMessage(code);
}

/** The codes after which waiting a little and trying the same paper again can work. */
export const WAIT_AND_RETRY = new Set(["provider_busy", "question_in_flight"]);

/** The codes after which no further card can be made today: stop the whole run. */
export const STOP_THE_RUN = new Set([
  "allowance_spent",
  "ceiling_reached",
  "provider_exhausted",
  "not_signed_in",
  "anonymous_not_allowed",
  "ai_not_configured",
  "not_configured",
]);

export const WRITTEN_BY_AI = draft(
  "Written by AI from this paper. Check the highlighted passage before you rely on it.",
);

/** A card the owner read, sentence by sentence (the demo's). It replaces WRITTEN_BY_AI. */
export const CHECKED_BY_PERSON = draft("Written by AI, checked by a person");

/** A student's card the second check could not read (busy, out of quota, or incomplete). */
export const NOT_DOUBLE_CHECKED = draft("Not double-checked.");

/** Said before the one-line reason next to a sentence the second reader doubted. */
export const CHECK_THIS_ONE = draft("Check this one:");

export function noFieldFilled(): string {
  return draft(
    "LitLens could not fill any field from the passages it read, so no card was saved. It still counts as one of today's cards.",
  );
}

export function removedFromCard(count: number): string {
  return count === 1
    ? draft("One sentence was left out because it could not be checked against the paper.")
    : draft(
        `${count} sentences were left out because they could not be checked against the paper.`,
      );
}
