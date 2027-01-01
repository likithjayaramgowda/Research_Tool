/** The browser's side of `POST /api/v1/topics/{id}/relevance`. */
import { AskError, codeFrom } from "@/lib/questions/ask";
import { type RelevanceLabel, labelFromStored } from "./types";

/** The most papers one call judges (the API refuses more). */
export const PAPERS_PER_CALL = 4;

export interface WireResult {
  paper_id: string;
  status: "checked" | "not_checked";
  verdict?: string;
  reason?: string;
  citations?: string[];
  topic?: string;
  problem?: string;
}

export interface CheckedPaper {
  paperId: string;
  label: RelevanceLabel;
  reason: string;
  citations: string[];
  topic: string;
}

export interface RelevanceReply {
  checked: CheckedPaper[];
  /** Papers the model or the checks gave no usable verdict for. */
  notChecked: string[];
  remaining: number;
}

export function replyFrom(body: unknown): RelevanceReply | null {
  if (typeof body !== "object" || body === null) return null;
  const { results, remaining } = body as { results?: unknown; remaining?: unknown };
  if (!Array.isArray(results) || typeof remaining !== "number") return null;
  const checked: CheckedPaper[] = [];
  const notChecked: string[] = [];
  for (const item of results as WireResult[]) {
    if (typeof item?.paper_id !== "string") return null;
    const label = labelFromStored(item.verdict);
    if (
      item.status === "checked" &&
      label &&
      typeof item.reason === "string" &&
      typeof item.topic === "string"
    ) {
      checked.push({
        paperId: item.paper_id,
        label,
        reason: item.reason,
        citations: Array.isArray(item.citations) ? item.citations : [],
        topic: item.topic,
      });
    } else {
      notChecked.push(item.paper_id);
    }
  }
  return { checked, notChecked, remaining };
}

/** Judges up to four papers. Throws `AskError` with the API's code for any refusal or failure. */
export async function checkRelevance(
  token: string,
  topicId: string,
  paperIds: string[],
  fetcher: typeof fetch = fetch,
  signal?: AbortSignal,
): Promise<RelevanceReply> {
  let response: Response;
  try {
    response = await fetcher(`/api/v1/topics/${encodeURIComponent(topicId)}/relevance`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ paper_ids: paperIds }),
      signal,
    });
  } catch {
    throw new AskError("network");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new AskError(codeFrom(response.status, body));
  const reply = replyFrom(body);
  if (!reply) throw new AskError("provider_unavailable");
  return reply;
}
