/**
 * Hearing about the visitor's papers as the worker changes them (slice 1.4).
 *
 * Realtime sends inserts and updates, and only for rows the subscriber's own token could read
 * (the papers policy, D31). It sends no deletes at all, because a policy cannot be checked
 * against a row that is gone; so while a paper is unsettled the library also reads again every
 * few seconds, which covers a deletion elsewhere and a dropped connection.
 */
import type { SupabaseClient } from "@supabase/supabase-js";

export const POLL_MS = 10_000;
/** A paper that is only waiting to start changes rarely, and each read costs the database. */
export const SLOW_POLL_MS = 60_000;
const FAST_FOR_MS = 60_000;
const GIVE_UP_AFTER_MS = 5 * 60_000;

/**
 * How long to wait before the next re-read, or null to stop (Realtime still tells us, and the
 * page reads again on any event). `waitedMs` is how long this wait has gone on without a paper
 * being picked up. A paper a worker has is read every 10 s, as before.
 */
export function nextReadDelay(waitedMs: number, anyBeingWorked: boolean): number | null {
  if (anyBeingWorked || waitedMs < FAST_FOR_MS) return POLL_MS;
  return waitedMs < GIVE_UP_AFTER_MS ? SLOW_POLL_MS : null;
}

/**
 * Calls `changed` when something may differ: on each event, and once the subscription is live
 * (a change made while connecting would otherwise be missed). Returns the way to stop.
 */
export function watchPapers(
  client: SupabaseClient,
  userId: string,
  changed: () => void,
): () => void {
  let stopped = false;
  const channel = client
    .channel(`papers:${userId}:${crypto.randomUUID()}`)
    .on("postgres_changes", { event: "*", schema: "public", table: "papers" }, () => changed());
  // The token must be in place before joining, or the events are checked as nobody and dropped.
  void client.realtime
    .setAuth()
    .catch(() => {})
    .then(() => {
      if (stopped) return;
      channel.subscribe((status) => {
        if (status === "SUBSCRIBED") changed();
      });
    });
  return () => {
    stopped = true;
    void client.removeChannel(channel);
  };
}

/** Wraps a read so that a burst of events causes one read at a time and one more afterwards. */
export function oneAtATime(read: () => Promise<unknown>): () => Promise<void> {
  let running: Promise<void> | null = null;
  let again = false;
  return function run(): Promise<void> {
    if (running) {
      again = true;
      return running;
    }
    running = (async () => {
      try {
        do {
          again = false;
          await read();
        } while (again);
      } finally {
        running = null;
      }
    })();
    return running;
  };
}
