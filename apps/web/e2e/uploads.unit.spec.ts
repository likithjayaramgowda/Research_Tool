import { isAccountCode } from "../src/lib/account/delete";
import { isFindCode } from "../src/lib/find/api";
import { isRefusalCode } from "../src/lib/questions/messages";
import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { errorCodeFrom, toUploadError, UploadError, uploadApi } from "../src/lib/uploads/api";
import * as limits from "../src/lib/uploads/limits";
import { isUploadErrorCode, uploadMessage } from "../src/lib/uploads/messages";
import { checkUpload, declaredType, formatSize } from "../src/lib/uploads/validate";

const read = (file: string) => readFileSync(path.resolve(__dirname, "../../..", file), "utf8");

/** `NAME = 20 * MIB` or `NAME = 30` in limits.py. */
function pythonLimit(name: string): number {
  const found = new RegExp(`^${name} = (\\d+)( \\* MIB)?$`, "m").exec(
    read("packages/core/src/litlens_core/limits.py"),
  );
  if (!found) throw new Error(`no ${name} in limits.py`);
  return Number(found[1]) * (found[2] ? 1024 * 1024 : 1);
}

const pdf = (size: number, name = "a.pdf", type = "application/pdf") => ({ name, size, type });

test("the browser's limits equal the server's", () => {
  expect(limits.MAX_FILE_BYTES).toBe(pythonLimit("MAX_FILE_BYTES"));
  expect(limits.MAX_STUDENT_BYTES).toBe(pythonLimit("MAX_STUDENT_BYTES"));
  expect(limits.MAX_PAPERS).toBe(pythonLimit("MAX_PAPERS"));
});

test("every refusal code the API can send has a sentence", () => {
  const source = read("api/app/errors.py");
  const codes = [...source.matchAll(/^ {4}"([a-z_]+)": \(\s*\d{3},/gm)].map((m) => m[1]);
  expect(codes.length).toBeGreaterThanOrEqual(13);
  for (const code of codes) {
    // Codes for questions (slice 2.3) have their sentences in lib/questions/messages.ts; those
    // for finding papers (D44) in lib/find/api.ts.
    const known =
      isUploadErrorCode(code) || isRefusalCode(code) || isAccountCode(code) || isFindCode(code);
    expect(known, code).toBe(true);
    if (isUploadErrorCode(code)) expect(uploadMessage(code).length).toBeGreaterThan(10);
  }
});

test("checkUpload, at and just past each limit", () => {
  expect(checkUpload(pdf(limits.MAX_FILE_BYTES), [])).toBeNull();
  expect(checkUpload(pdf(limits.MAX_FILE_BYTES + 1), [])).toBe("file_too_large");
  expect(checkUpload(pdf(0), [])).toBe("file_empty");
  expect(checkUpload(pdf(1, " "), [])).toBe("invalid_file_name");
  expect(checkUpload(pdf(1, `${"x".repeat(252)}.pdf`), [])).toBe("invalid_file_name");
  expect(checkUpload(pdf(1, "a.txt", "text/plain"), [])).toBe("not_a_pdf");
  expect(checkUpload(pdf(1, "a.pdf", "text/plain"), [])).toBe("not_a_pdf");
  expect(checkUpload(pdf(1, "a.docx"), [])).toBe("not_a_pdf");
  expect(checkUpload(pdf(1), new Array(29).fill(1))).toBeNull();
  expect(checkUpload(pdf(1), new Array(30).fill(1))).toBe("paper_limit_reached");
  expect(checkUpload(pdf(10), [limits.MAX_STUDENT_BYTES - 10])).toBeNull();
  expect(checkUpload(pdf(11), [limits.MAX_STUDENT_BYTES - 10])).toBe("storage_limit_reached");
});

test("a PDF with no type is judged by its name; a stated type is believed", () => {
  expect(declaredType(pdf(1, "A.PDF", ""))).toBe("application/pdf");
  expect(declaredType(pdf(1, "a.txt", ""))).toBe("");
  expect(declaredType(pdf(1, "a.pdf", "text/plain"))).toBe("text/plain");
});

test("sizes read in binary units", () => {
  expect(formatSize(1)).toBe("1 KB");
  expect(formatSize(340 * 1024)).toBe("340 KB");
  expect(formatSize(limits.MAX_FILE_BYTES)).toBe("20.0 MB");
});

test("a refusal body becomes a code, and anything unknown a safe one", () => {
  expect(errorCodeFrom(409, { detail: { code: "paper_limit_reached" } })).toBe(
    "paper_limit_reached",
  );
  expect(errorCodeFrom(401, null)).toBe("not_signed_in");
  expect(errorCodeFrom(500, "<html>")).toBe("supabase_unavailable");
  expect(errorCodeFrom(422, { detail: [{ msg: "bad" }] })).toBe("supabase_unavailable");
  expect(errorCodeFrom(409, { detail: { code: "toString" } })).toBe("supabase_unavailable");
  expect(toUploadError(new TypeError("fetch failed")).code).toBe("network");
  expect(toUploadError(new UploadError("file_empty")).code).toBe("file_empty");
});

test("without a session no request is made", async () => {
  await expect(uploadApi(async () => null).cleanup()).rejects.toMatchObject({
    code: "not_signed_in",
  });
});
