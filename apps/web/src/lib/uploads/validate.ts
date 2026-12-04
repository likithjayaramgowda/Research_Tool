import {
  MAX_FILE_BYTES,
  MAX_FILE_NAME_LENGTH,
  MAX_PAPERS,
  MAX_STUDENT_BYTES,
  PDF_TYPE,
} from "./limits";
import type { UploadErrorCode } from "./messages";

/** The parts of a File that the checks read. */
export interface FileFacts {
  name: string;
  size: number;
  type: string;
}

/**
 * The content type to declare for a file. Some systems give a PDF no type at all, so the name
 * decides then; a file that says it is something else is believed.
 */
export function declaredType(file: FileFacts): string {
  if (file.type) return file.type;
  return file.name.toLowerCase().endsWith(".pdf") ? PDF_TYPE : "";
}

/**
 * What is wrong with adding this file to a library holding papers of these sizes, or null.
 * The same rules, in the same order, as litlens_core.uploads on the server.
 */
export function checkUpload(file: FileFacts, heldSizes: readonly number[]): UploadErrorCode | null {
  if (!file.name.trim() || file.name.length > MAX_FILE_NAME_LENGTH) return "invalid_file_name";
  if (declaredType(file) !== PDF_TYPE || !file.name.toLowerCase().endsWith(".pdf")) {
    return "not_a_pdf";
  }
  if (file.size <= 0) return "file_empty";
  if (file.size > MAX_FILE_BYTES) return "file_too_large";
  if (heldSizes.length >= MAX_PAPERS) return "paper_limit_reached";
  const held = heldSizes.reduce((sum, size) => sum + size, 0);
  if (held + file.size > MAX_STUDENT_BYTES) return "storage_limit_reached";
  return null;
}

/** "340 KB", "2.4 MB": binary units, as the limits are (D30). */
export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
