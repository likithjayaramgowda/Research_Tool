/**
 * What the library says while a paper is processed, and why one failed (ADR 0015).
 *
 * The reason codes are the worker's (worker/litlens_worker/errors.py); a unit test keeps the two
 * lists in step.
 */
import { draft } from "@/lib/copy";
import type { LibraryStatus } from "./papers";

export const STATUS_TEXT: Record<LibraryStatus, string> = {
  uploading: draft("Upload not finished. Delete it and upload the file again."),
  uploaded: draft("Uploaded, waiting to be processed"),
  reading: draft("Reading"),
  parsing: draft("Reading the pages"),
  chunking: draft("Splitting into passages"),
  embedding: draft("Indexing the passages"),
  ready: draft("Ready"),
  failed: draft("This file could not be processed."),
};

/** A paper whose worker would not start because its monthly allowance is spent. */
export const PAUSED_TEXT = draft("Processing is paused until next month's allowance");

const FAILURE_REASONS: Record<string, string> = {
  too_many_pages: draft("This paper has more than 60 pages."),
  no_text_layer: draft(
    "This PDF has no selectable text. It looks like a scan, which LitLens cannot read yet.",
  ),
  encrypted_pdf: draft("This PDF is protected by a password. Upload a copy without one."),
  corrupt_pdf: draft("This file is damaged or is not a real PDF."),
  file_missing: draft("The stored file could not be found. Delete this paper and upload it again."),
  file_larger_than_declared: draft(
    "The file that arrived was larger than expected, so it was removed. Upload it again.",
  ),
  no_text: draft("No readable text was found in this paper."),
  processing_failed: draft(
    "Processing failed after several tries. Delete this paper and upload it again.",
  ),
};

/** The sentence for a failed paper. A code this page does not know still gets a plain answer. */
export function failureReason(code: string | null): string {
  return code !== null && Object.hasOwn(FAILURE_REASONS, code)
    ? FAILURE_REASONS[code]
    : STATUS_TEXT.failed;
}

/** The codes with a sentence of their own. */
export function knownFailureCodes(): string[] {
  return Object.keys(FAILURE_REASONS);
}

const ACTIVE: ReadonlySet<LibraryStatus> = new Set(["reading", "parsing", "chunking", "embedding"]);

/** A worker has this paper now: show how far it has got. */
export function isBeingProcessed(status: LibraryStatus): boolean {
  return ACTIVE.has(status);
}

/** The paper is still on its way to ready or failed, so its row may change at any moment. */
export function isUnsettled(status: LibraryStatus): boolean {
  return status === "uploaded" || ACTIVE.has(status);
}
