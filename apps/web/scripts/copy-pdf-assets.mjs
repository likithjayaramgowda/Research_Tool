// Copies the files PDF.js fetches while it runs (its worker, fonts, character maps and image
// decoders) into public/, under the library's version so a new release is never served stale.
// Run by `pnpm dev` and `pnpm build`; the copies are git-ignored.
import { cpSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const from = path.join(web, "node_modules/pdfjs-dist");
const { version } = JSON.parse(readFileSync(path.join(from, "package.json"), "utf8"));
const out = path.join(web, "public/pdfjs");

rmSync(out, { recursive: true, force: true });
mkdirSync(path.join(out, version), { recursive: true });
cpSync(
  path.join(from, "legacy/build/pdf.worker.min.mjs"),
  path.join(out, version, "pdf.worker.min.mjs"),
);
for (const folder of ["standard_fonts", "cmaps", "wasm"]) {
  cpSync(path.join(from, folder), path.join(out, version, folder), { recursive: true });
}
cpSync(path.join(from, "LICENSE"), path.join(out, version, "LICENSE"));
