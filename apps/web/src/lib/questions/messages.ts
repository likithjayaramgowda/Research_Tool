import { mentionName } from "@/lib/citation";
import { draft } from "@/lib/copy";
import { PAUSED_MESSAGE } from "@/lib/uploads/messages";

/**
 * The sentence shown for each way a question can end without an answer. The codes come from the
 * API (api/app/errors.py); `network` is the browser's own.
 *
 * `ceiling_reached` (our own daily limit) and `provider_exhausted` (the AI service ran dry) share
 * one sentence on purpose (owner's decision, 2026-12-06): the student's next step is the same.
 * The API keeps them apart in its logs. `provider_busy` (a per-minute limit) is different: it clears
 * in seconds, so it must never say the day's allowance is gone.
 */
const REFUSALS = {
  question_empty: draft("Type a question first."),
  question_too_long: draft("That question is too long. Keep it under 500 characters."),
  question_in_flight: draft(
    "Your last question is still being answered. Ask again when it has finished.",
  ),
  allowance_spent: draft("You have used all of today's questions. They come back tomorrow."),
  ceiling_reached: PAUSED_MESSAGE,
  provider_exhausted: PAUSED_MESSAGE,
  // The per-minute limit, which clears in seconds. Not the daily message: nothing is used up.
  provider_busy: draft("LitLens is busy. Try again in a minute."),
  provider_unavailable: draft("The AI service is not answering. Try again in a moment."),
  search_unavailable: draft("Searching the papers failed. Try again in a moment."),
  supabase_unavailable: draft("The library could not be reached. Try again."),
  not_signed_in: draft("Your session has ended. Sign in again."),
  library_needs_account: draft(
    "Your own library needs a Google account. The demo is open to everyone.",
  ),
  ai_not_configured: draft("Questions are not set up on this site."),
  too_many_papers: draft("Ask about at most 5 papers at a time."),
  paper_not_ready: draft("One of the chosen papers isn't ready yet."),
  paper_not_in_library: draft("One of the chosen papers is not in this library."),
  topic_not_found: draft("That topic no longer exists. Reload the page."),
  not_configured: draft("Questions are not set up on this site."),
  // Relevance and research gaps (slices 3.2 and 3.3); lib/relevance and lib/gaps word them better.
  topic_text_empty: draft("Write what you are researching first, then check your papers."),
  not_enough_gaps: draft(
    "Ideas need the stated gaps of at least 3 papers. Find those of more papers first.",
  ),
  network: draft("The server could not be reached. Check your connection and try again."),
} as const;

export type RefusalCode = keyof typeof REFUSALS;

export function isRefusalCode(code: unknown): code is RefusalCode {
  return typeof code === "string" && Object.hasOwn(REFUSALS, code);
}

/** The words for a refusal code; anything unknown reads as "the service did not answer". */
export function refusalMessage(code: string): string {
  return isRefusalCode(code) ? REFUSALS[code] : REFUSALS.provider_unavailable;
}

/** When the search found nothing close enough, so the model was never asked. */
export function noEvidenceMessage(workspace: "library" | "demo"): string {
  return workspace === "demo"
    ? draft("I can't find this in the demo papers.")
    : draft("I can't find this in your papers.");
}

/** When the model answered but the answer could not be checked against the papers. */
export function unverifiedMessage(): string {
  return draft(
    "I couldn't put together an answer I could check against your papers, so I'm not showing one. Try asking in different words.",
  );
}

/** Under an answer that had sentences taken out. */
export function removedNote(count: number): string {
  return count === 1
    ? draft("One sentence was left out because it could not be checked against your papers.")
    : draft(
        `${count} sentences were left out because they could not be checked against your papers.`,
      );
}

/** Beside an answer about several papers, for each one that had nothing close enough (D37). */
export function nothingRelevantNote(title: string | null): string {
  return draft(`Nothing relevant found in ${title ? mentionName(title) : "one of the papers"}`);
}
