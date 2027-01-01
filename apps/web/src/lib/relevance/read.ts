/** Reading and saving the topic text and the saved verdicts, with the visitor's own session. */
import type { SupabaseClient } from "@supabase/supabase-js";

import { IDS_PER_READ } from "@/lib/cards/read";
import { type Verdict, labelFromStored } from "./types";

/** The longest topic text the database takes (see the migration). */
export const TOPIC_TEXT_MAX = 500;

export async function loadTopicText(client: SupabaseClient, topicId: string): Promise<string> {
  const reply = await client.from("collections").select("research_topic").eq("id", topicId);
  if (reply.error || !Array.isArray(reply.data)) throw new Error("the topic could not be read");
  const text = (reply.data[0] as { research_topic?: unknown } | undefined)?.research_topic;
  return typeof text === "string" ? text : "";
}

export async function saveTopicText(
  client: SupabaseClient,
  topicId: string,
  text: string,
): Promise<void> {
  const clean = text.trim().slice(0, TOPIC_TEXT_MAX);
  const reply = await client
    .from("collections")
    .update({ research_topic: clean === "" ? null : clean })
    .eq("id", topicId);
  if (reply.error) throw new Error("the topic could not be saved");
}

export function verdictFromRow(row: unknown): Verdict | null {
  if (typeof row !== "object" || row === null) return null;
  const r = row as Record<string, unknown>;
  const label = labelFromStored(r.verdict);
  if (
    !label ||
    typeof r.paper_id !== "string" ||
    typeof r.reason !== "string" ||
    typeof r.topic !== "string"
  ) {
    return null;
  }
  const citations = Array.isArray(r.citations)
    ? r.citations.filter((c): c is string => typeof c === "string")
    : [];
  return { paperId: r.paper_id, label, reason: r.reason, citations, topic: r.topic };
}

export async function loadVerdicts(client: SupabaseClient, paperIds: string[]): Promise<Verdict[]> {
  const found: Verdict[] = [];
  for (let from = 0; from < paperIds.length; from += IDS_PER_READ) {
    const reply = await client
      .from("relevance")
      .select("paper_id, verdict, reason, citations, topic")
      .in("paper_id", paperIds.slice(from, from + IDS_PER_READ));
    if (reply.error || !Array.isArray(reply.data)) throw new Error("verdicts could not be read");
    for (const row of reply.data) {
      const verdict = verdictFromRow(row);
      if (verdict) found.push(verdict);
    }
  }
  return found;
}
