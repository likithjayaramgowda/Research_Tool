/** The real worker and the test PDFs, run from a browser test as a developer would run them. */
import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const ROOT = path.resolve(__dirname, "../../../..");

/** A generated PDF (worker/tests/pdfs.py): "normal", "scanned", "long" or "encrypted". */
export function testPdf(kind: "normal" | "scanned", name: string) {
  const file = path.join(mkdtempSync(path.join(tmpdir(), "litlens-")), name);
  execFileSync("uv", ["run", "python", "worker/tests/pdfs.py", kind, file], { cwd: ROOT });
  return { name, mimeType: "application/pdf", buffer: readFileSync(file) };
}

/** Puts one processed test paper in the local demo library, or takes it out again. */
export function demoPaper(action: "add" | "remove", arxivId?: string): string {
  const args = ["run", "python", "worker/tests/demo_local.py", action];
  const out = execFileSync("uv", arxivId ? [...args, arxivId] : args, { cwd: ROOT });
  return String(out).trim().split("\n").at(-1) ?? ""; // the paper's id
}

export interface WorkerOutcome {
  result: "ready" | "failed" | "gone" | "skipped";
  reason: string | null;
}

/**
 * Process one paper's job and no other, so tests running side by side do not take each other's.
 * `pause` slows the stages enough to be seen. The model-free parser, which CI has.
 */
export function runWorker(paperId: string, pause = 0): Promise<WorkerOutcome> {
  const args = ["run", "python", "-m", "litlens_worker.local", "--paper", paperId];
  args.push("--wait", "30", "--parser", "pdfium", "--pause", String(pause));
  const child = spawn("uv", args, { cwd: ROOT, stdio: ["ignore", "pipe", "pipe"] });
  let out = "";
  let errors = "";
  child.stdout.on("data", (data) => (out += String(data)));
  child.stderr.on("data", (data) => (errors += String(data)));
  return new Promise((resolve, reject) => {
    const limit = setTimeout(() => child.kill(), 120_000);
    child.on("close", (code) => {
      clearTimeout(limit);
      const last = out.trim().split("\n").at(-1) ?? "";
      if (code === 0 && last.startsWith("{")) resolve(JSON.parse(last) as WorkerOutcome);
      else reject(new Error(`the worker ended with ${code}: ${errors.slice(-2000)}`));
    });
  });
}

/** The worker's deletion run, as Modal would start it (local Supabase only). */
export function runDeletions(): { accounts: number; failed: number } {
  const args = ["run", "python", "-m", "litlens_worker.local", "--delete-accounts"];
  const out = execFileSync("uv", [...args, "--parser", "pdfium"], { cwd: ROOT });
  return JSON.parse(String(out).trim().split("\n").at(-1) ?? "") as {
    accounts: number;
    failed: number;
  };
}
