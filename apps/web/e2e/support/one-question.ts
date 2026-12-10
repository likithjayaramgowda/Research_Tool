import { mkdir, rmdir, stat } from "node:fs/promises";
import path from "node:path";

import { STATE_DIR } from "./env";

// A student may have one question in flight (D39), and the tests that ask for real all ask as
// the same seed student, from workers running side by side. So they take turns: whoever makes
// this folder may ask, and removes it when the answer has arrived.
const LOCK = path.join(STATE_DIR, "asking.lock");
/** Longer than any answer takes. A folder older than this was left by a run that was killed. */
const STALE_MS = 90_000;

export async function oneQuestionAtATime<T>(ask: () => Promise<T>): Promise<T> {
  for (;;) {
    try {
      await mkdir(LOCK);
      break;
    } catch {
      const age = await stat(LOCK).then(
        (found) => Date.now() - found.mtimeMs,
        () => 0,
      );
      if (age > STALE_MS) await rmdir(LOCK).catch(() => {});
      else await new Promise((wait) => setTimeout(wait, 200));
    }
  }
  try {
    return await ask();
  } finally {
    await rmdir(LOCK).catch(() => {});
  }
}
