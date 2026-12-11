import { draft } from "@/lib/copy";

/**
 * The sentence shown for each refusal. The codes come from the API (api/app/errors.py); the last
 * two are the browser's own, for steps that never reach it.
 */
// "The demo answers still work": precomputed answers are never metered (D24c).
export const PAUSED_MESSAGE = draft(
  "Live questions are paused: the AI allowance for today is used up. The demo answers still work.",
);

const MESSAGES = {
  invalid_file_name: draft("The file name is empty or too long."),
  not_a_pdf: draft("Only PDF files can be uploaded."),
  file_empty: draft("This file is empty."),
  file_too_large: draft("This file is larger than 20 MB."),
  paper_limit_reached: draft(
    "Your library already holds 30 papers. Delete one to make room for another.",
  ),
  storage_limit_reached: draft(
    "This file would take your library over 50 MB. Delete a paper to make room.",
  ),
  // The site-wide caps. Neither says how many places are left (D39).
  processing_full: draft("Processing is full this month. Uploads open again next month."),
  libraries_full: draft(
    "LitLens has no room for another library at the moment. The demo is still open to you.",
  ),
  // One student's share of the month (D39).
  student_limit_reached: draft(
    "You have reached this month's limit of 40 processed papers. Uploads open again next month.",
  ),
  not_signed_in: draft("Your session has ended. Sign in again."),
  anonymous_not_allowed: draft("Uploading needs a Google account."),
  paper_not_found: draft("This paper is no longer in your library."),
  topic_not_found: draft("That topic no longer exists. Reload the page."),
  file_missing: draft("The file did not arrive. Try uploading it again."),
  file_larger_than_declared: draft(
    "The file that arrived was larger than expected, so it was removed. Try uploading it again.",
  ),
  supabase_unavailable: draft("The library could not be reached. Try again."),
  not_configured: draft("Uploads are not set up on this site."),
  // One sentence for both "our daily ceiling was reached" and "the provider ran dry": the student's
  // next step is the same. The codes stay distinct in the API and its logs (ADR 0018).
  provider_exhausted: PAUSED_MESSAGE,
  ceiling_reached: PAUSED_MESSAGE,
  provider_unavailable: draft("The AI service is not answering. Try again in a moment."),
  upload_failed: draft("The file could not be sent to storage. Try again."),
  network: draft("The server could not be reached. Check your connection and try again."),
} as const;

export type UploadErrorCode = keyof typeof MESSAGES;

export function isUploadErrorCode(code: unknown): code is UploadErrorCode {
  return typeof code === "string" && Object.hasOwn(MESSAGES, code);
}

export function uploadMessage(code: UploadErrorCode): string {
  return MESSAGES[code];
}
