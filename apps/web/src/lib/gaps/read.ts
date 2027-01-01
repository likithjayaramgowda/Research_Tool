/** Reading saved stated gaps and ideas, and asking for new ones. */
import type { SupabaseClient } from "@supabase/supabase-js";

import { IDS_PER_READ } from "@/lib/cards/read";
import { AskError, codeFrom } from "@/lib/questions/ask";
import type { Idea, IdeaQuote, IdeaSet, PaperGaps, StatedGap } from "./types";

function str(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

export function itemFrom(raw: unknown): StatedGap | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  const quote = str(r.quote);
  const label = str(r.label);
  const chunk = str(r.chunk);
  if (!quote || !label || !chunk) return null;
  return { quote, label, chunk, page: typeof r.page_start === "number" ? r.page_start : null };
}

export function gapsFromRow(row: unknown): PaperGaps | null {
  if (typeof row !== "object" || row === null) return null;
  const r = row as Record<string, unknown>;
  if (typeof r.paper_id !== "string" || !Array.isArray(r.items)) return null;
  return {
    paperId: r.paper_id,
    items: r.items.map(itemFrom).filter((i): i is StatedGap => i !== null),
  };
}

function quoteFrom(raw: unknown): IdeaQuote | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  const paperId = str(r.paper_id);
  const quote = str(r.quote);
  const chunk = str(r.chunk);
  return paperId && quote && chunk ? { paperId, quote, chunk } : null;
}

export function ideaSetFrom(row: unknown): IdeaSet | null {
  if (typeof row !== "object" || row === null) return null;
  const r = row as Record<string, unknown>;
  if (!Array.isArray(r.ideas) || !Array.isArray(r.paper_ids)) return null;
  const ideas: Idea[] = [];
  for (const raw of r.ideas) {
    const i = raw as Record<string, unknown> | null;
    const idea = str(i?.idea);
    const why = str(i?.why);
    if (!i || !idea || !why || !Array.isArray(i.quotes)) continue;
    const quotes = i.quotes.map(quoteFrom).filter((q): q is IdeaQuote => q !== null);
    if (quotes.length > 0) ideas.push({ idea, why, quotes });
  }
  return {
    ideas,
    paperIds: r.paper_ids.filter((p): p is string => typeof p === "string"),
  };
}

export async function loadGaps(client: SupabaseClient, paperIds: string[]): Promise<PaperGaps[]> {
  const found: PaperGaps[] = [];
  for (let from = 0; from < paperIds.length; from += IDS_PER_READ) {
    const reply = await client
      .from("stated_gaps")
      .select("paper_id, items")
      .in("paper_id", paperIds.slice(from, from + IDS_PER_READ));
    if (reply.error || !Array.isArray(reply.data)) throw new Error("gaps could not be read");
    for (const row of reply.data) {
      const gaps = gapsFromRow(row);
      if (gaps) found.push(gaps);
    }
  }
  return found;
}

export async function loadIdeas(client: SupabaseClient, topicId: string): Promise<IdeaSet | null> {
  const reply = await client
    .from("gap_ideas")
    .select("ideas, paper_ids")
    .eq("collection_id", topicId);
  if (reply.error || !Array.isArray(reply.data)) throw new Error("ideas could not be read");
  return reply.data.length > 0 ? ideaSetFrom(reply.data[0]) : null;
}

async function post(token: string, path: string, fetcher: typeof fetch): Promise<unknown> {
  let response: Response;
  try {
    response = await fetcher(path, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
  } catch {
    throw new AskError("network");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new AskError(codeFrom(response.status, body));
  return body;
}

export interface StatedReply {
  gaps: PaperGaps;
  remaining: number;
}

/** Finds (again) the gaps one paper's authors state. Throws `AskError` for a refusal. */
export async function findStatedGaps(
  token: string,
  paperId: string,
  fetcher: typeof fetch = fetch,
): Promise<StatedReply> {
  const body = (await post(
    token,
    `/api/v1/papers/${encodeURIComponent(paperId)}/gaps`,
    fetcher,
  )) as { items?: unknown; remaining?: unknown; paper_id?: unknown } | null;
  if (!body || !Array.isArray(body.items) || typeof body.remaining !== "number") {
    throw new AskError("provider_unavailable");
  }
  const items = body.items.map(itemFrom).filter((i): i is StatedGap => i !== null);
  return { gaps: { paperId, items }, remaining: body.remaining };
}

export interface IdeasReply {
  set: IdeaSet | null;
  message: string | null;
  remaining: number;
}

/** Asks for ideas from this topic's stated gaps. Throws `AskError` for a refusal. */
export async function makeIdeas(
  token: string,
  topicId: string,
  fetcher: typeof fetch = fetch,
): Promise<IdeasReply> {
  const body = (await post(
    token,
    `/api/v1/topics/${encodeURIComponent(topicId)}/gap-ideas`,
    fetcher,
  )) as { ideas?: unknown; paper_ids?: unknown; message?: unknown; remaining?: unknown } | null;
  if (!body || !Array.isArray(body.ideas) || typeof body.remaining !== "number") {
    throw new AskError("provider_unavailable");
  }
  const set =
    body.ideas.length > 0 ? ideaSetFrom({ ideas: body.ideas, paper_ids: body.paper_ids }) : null;
  return {
    set,
    message: typeof body.message === "string" ? body.message : null,
    remaining: body.remaining,
  };
}
