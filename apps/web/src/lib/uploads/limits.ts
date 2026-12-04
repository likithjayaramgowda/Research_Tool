/**
 * The upload limits (R4), for checking in the browser before asking the server.
 *
 * The server and the database are the authority; these only save a wasted request. They must
 * equal packages/core/src/litlens_core/limits.py, and a unit test reads that file to prove it.
 */

const MIB = 1024 * 1024;

export const MAX_FILE_BYTES = 20 * MIB;
export const MAX_STUDENT_BYTES = 50 * MIB;
export const MAX_PAPERS = 30;
export const MAX_FILE_NAME_LENGTH = 255;
export const PDF_TYPE = "application/pdf";
