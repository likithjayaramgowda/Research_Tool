/** The browser's side of `POST /api/v1/papers/{id}/card`. */
import { AskError, codeFrom } from "@/lib/questions/ask";
import type { WireCardReply } from "./wire";

/** Makes (or remakes) a card. Throws `AskError` with the API's code for any refusal or failure. */
export async function makeCard(
  token: string,
  paperId: string,
  fetcher: typeof fetch = fetch,
  signal?: AbortSignal,
): Promise<WireCardReply> {
  let response: Response;
  try {
    response = await fetcher(`/api/v1/papers/${encodeURIComponent(paperId)}/card`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      signal,
    });
  } catch {
    throw new AskError("network");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new AskError(codeFrom(response.status, body));
  if (typeof body !== "object" || body === null || !("status" in body)) {
    throw new AskError("provider_unavailable");
  }
  return body as WireCardReply;
}
