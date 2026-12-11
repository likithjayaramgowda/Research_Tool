/**
 * Topics (D40). A student's papers are split into topics; every question, @-mention and search
 * stays inside the current one. In the database a topic is a collection.
 *
 * The browser reads and writes them with the visitor's own session: row-level security and column
 * grants allow a student to create a topic, rename it and delete it, and nothing else.
 */
import type { SupabaseClient } from "@supabase/supabase-js";

import { draft } from "@/lib/copy";

export interface Topic {
  id: string;
  name: string;
  /** Demo topics have one, for the address bar (/demo?topic=…). */
  slug: string | null;
}

/** Must equal MAX_TOPICS in packages/core/src/litlens_core/limits.py (the database enforces it). */
export const MAX_TOPICS = 10;
export const MAX_TOPIC_NAME = 60;
/** The topic every student starts with. */
export const DEFAULT_TOPIC_NAME = "My papers";

export type TopicErrorCode = "limit" | "failed";

export class TopicError extends Error {
  constructor(readonly code: TopicErrorCode) {
    super(code);
    this.name = "TopicError";
  }
}

export function topicMessage(code: TopicErrorCode): string {
  return code === "limit"
    ? draft("You have 10 topics, the most you can have. Delete one to make another.")
    : draft("That did not work. Try again.");
}

/** The name as it will be saved, or null if it is empty or too long. */
export function cleanTopicName(raw: string): string | null {
  const name = raw.trim().replace(/\s+/g, " ");
  // Spread, so a character outside the basic plane counts once, as the database counts it.
  const length = [...name].length;
  return length >= 1 && length <= MAX_TOPIC_NAME ? name : null;
}

/** The topic asked for by id or slug; otherwise the first. */
export function chooseTopic(topics: Topic[], wanted: string | null): Topic | null {
  return topics.find((t) => t.id === wanted || (t.slug && t.slug === wanted)) ?? topics[0] ?? null;
}

const toTopic = (row: Record<string, unknown>): Topic => ({
  id: row.id as string,
  name: row.name as string,
  slug: (row.slug as string | null | undefined) ?? null,
});

/** The student's own topics, oldest first. The owner filter keeps the demo's out. */
export async function listOwnTopics(client: SupabaseClient, userId: string): Promise<Topic[]> {
  const { data, error } = await client
    .from("collections")
    .select("id, name")
    .eq("owner_id", userId)
    .order("created_at")
    .order("id");
  if (error) throw error;
  return data.map(toTopic);
}

/** The demo topics that are ready to be seen, in their order. */
export async function listDemoTopics(client: SupabaseClient): Promise<Topic[]> {
  const { data, error } = await client
    .from("collections")
    .select("id, name, slug")
    .eq("is_demo", true)
    .eq("published", true)
    .order("position");
  if (error) throw error;
  return data.map(toTopic);
}

export async function createTopic(
  client: SupabaseClient,
  userId: string,
  name: string,
): Promise<Topic> {
  const { data, error } = await client
    .from("collections")
    .insert({ owner_id: userId, name })
    .select("id, name")
    .single();
  if (error) throw new TopicError(error.message === "topic_limit_reached" ? "limit" : "failed");
  return toTopic(data);
}

export async function renameTopic(client: SupabaseClient, id: string, name: string): Promise<void> {
  const { data, error } = await client
    .from("collections")
    .update({ name })
    .eq("id", id)
    .select("id");
  // No row changed: it is gone (deleted in another tab, say), so nothing was renamed.
  if (error || data.length === 0) throw new TopicError("failed");
}

/** Deletes the topic with its papers and saved questions. A topic already gone is fine. */
export async function deleteTopic(client: SupabaseClient, id: string): Promise<void> {
  const { error } = await client.from("collections").delete().eq("id", id);
  if (error) throw new TopicError("failed");
}
