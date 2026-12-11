/**
 * The browser's side of `POST /api/v1/questions`: send the question, read the stream as it comes.
 *
 * The API is on the same origin (D26) and is called with the visitor's own access token. A refusal
 * before the answer starts (an empty question, a spent allowance, a paused service) is an HTTP
 * error with a code; once the answer starts, everything arrives as newline-delimited JSON.
 */
import { type WireAnswer, parseEvent, splitLines } from "./wire";

export type Scope = "library" | "demo";

export interface AskHandlers {
  /** The question was accepted and charged; `remaining` is what is left today (null: free). */
  onStart(remaining: number | null): void;
  /** A piece of the DRAFT. It has not been checked yet: show it without citations. */
  onDraft(text: string): void;
  /** The checked answer, or a refusal with a status. This is the one to show as cited. */
  onFinal(answer: WireAnswer): void;
}

/** A refusal or a failure, as a code the app words itself (messages.ts). */
export class AskError extends Error {
  constructor(readonly code: string) {
    super(code);
    this.name = "AskError";
  }
}

/** The code in an API refusal body: `{"detail": {"code": ...}}`. */
export function codeFrom(status: number, body: unknown): string {
  const detail = (body as { detail?: { code?: unknown } } | null)?.detail;
  if (typeof detail?.code === "string") return detail.code;
  if (status === 401) return "not_signed_in";
  return "provider_unavailable";
}

/**
 * Asks, and resolves when the stream has ended. Throws `AskError` for any refusal or failure.
 * It reads to the very end on purpose: the API saves the answer and counts its tokens after the
 * last line, and a client that hung up early would cancel that.
 */
export async function askQuestion(
  token: string,
  question: string,
  scope: Scope,
  handlers: AskHandlers,
  signal?: AbortSignal,
  paperIds: string[] = [],
  fetcher: typeof fetch = fetch,
  topicId?: string,
): Promise<void> {
  let response: Response;
  try {
    response = await fetcher("/api/v1/questions", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        scope,
        ...(topicId ? { topic_id: topicId } : {}),
        ...(paperIds.length > 0 ? { paper_ids: paperIds } : {}),
      }),
      signal,
    });
  } catch {
    throw new AskError("network");
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new AskError(codeFrom(response.status, body));
  }
  if (!response.body) throw new AskError("network");

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  const handle = (line: string) => {
    const event = parseEvent(line);
    if (!event) return;
    if (event.type === "start") handlers.onStart(event.remaining);
    else if (event.type === "delta") handlers.onDraft(event.text);
    else if (event.type === "final") {
      finished = true;
      handlers.onFinal(event.answer);
    } else throw new AskError(event.code);
  };
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const { lines, rest } = splitLines(buffer + value);
      buffer = rest;
      lines.forEach(handle);
    }
    if (buffer.trim() !== "") handle(buffer);
  } catch (error) {
    if (error instanceof AskError) throw error;
    if (!finished) throw new AskError("network");
  }
  if (!finished) throw new AskError("network");
}
