/**
 * "Download my data" (slice 4.4): the student's topics, paper titles and saved questions and
 * answers, as one JSON file.
 *
 * It is built in the browser with the student's own session, so row-level security decides what
 * can be read. Those rules also let everyone read the demo, so every read here says whose rows it
 * wants. Saved history can grow past what one reply holds, so it is read in pages.
 */
import type { SupabaseClient } from "@supabase/supabase-js";

export interface TopicRow {
  id: string;
  name: string;
  created_at: string;
}

export interface PaperRow {
  collection_id: string;
  title: string | null;
  original_filename: string;
  created_at: string;
}

export interface MessageRow {
  collection_id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface SavedQuestion {
  asked_at: string;
  question: string;
  /** Null if the question was saved but its answer could not be. */
  answer: string | null;
}

export interface DataExport {
  exported_at: string;
  topics: {
    name: string;
    created_at: string;
    papers: { title: string | null; file_name: string; added_at: string }[];
    saved_questions: SavedQuestion[];
  }[];
}

/** Questions and answers are saved as two rows, question first: put each pair together. */
export function pairMessages(rows: MessageRow[]): SavedQuestion[] {
  const saved: SavedQuestion[] = [];
  for (const row of rows) {
    const last = saved.at(-1);
    if (row.role === "user") {
      saved.push({ asked_at: row.created_at, question: row.content, answer: null });
    } else if (last && last.answer === null) {
      last.answer = row.content;
    }
  }
  return saved;
}

export function buildExport(
  topics: TopicRow[],
  papers: PaperRow[],
  messages: MessageRow[],
  now: Date,
): DataExport {
  return {
    exported_at: now.toISOString(),
    topics: topics.map((topic) => ({
      name: topic.name,
      created_at: topic.created_at,
      papers: papers
        .filter((paper) => paper.collection_id === topic.id)
        .map((paper) => ({
          title: paper.title,
          file_name: paper.original_filename,
          added_at: paper.created_at,
        })),
      saved_questions: pairMessages(messages.filter((m) => m.collection_id === topic.id)),
    })),
  };
}

/** Reads pages until one comes back empty, however few rows the server puts in a page. */
export async function readAll<T>(page: (from: number) => Promise<T[]>): Promise<T[]> {
  const all: T[] = [];
  for (;;) {
    const rows = await page(all.length);
    if (rows.length === 0) return all;
    all.push(...rows);
  }
}

const PAGE = 1000;

function rows<T>(reply: { data: unknown; error: unknown }): T[] {
  if (reply.error || !Array.isArray(reply.data)) throw new Error("your data could not be read");
  return reply.data as T[];
}

export async function collectData(
  client: SupabaseClient,
  userId: string,
  now: Date = new Date(),
): Promise<DataExport> {
  const topics = rows<TopicRow>(
    await client
      .from("collections")
      .select("id,name,created_at")
      .eq("owner_id", userId)
      .order("created_at")
      .order("id"),
  );
  const ids = topics.map((topic) => topic.id);
  const inMyTopics = <T>(table: string, columns: string) =>
    readAll<T>(async (from) =>
      rows<T>(
        await client
          .from(table)
          .select(columns)
          .in("collection_id", ids)
          .order("created_at")
          .order("id")
          .range(from, from + PAGE - 1),
      ),
    );
  const papers = ids.length
    ? await inMyTopics<PaperRow>("papers", "collection_id,title,original_filename,created_at")
    : [];
  const messages = ids.length
    ? await inMyTopics<MessageRow>("messages", "collection_id,role,content,created_at")
    : [];
  return buildExport(topics, papers, messages, now);
}

/** Hands the file to the browser to save. */
export function saveFile(data: DataExport, page: Document = document): void {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const link = page.createElement("a");
  link.href = url;
  link.download = `litlens-data-${data.exported_at.slice(0, 10)}.json`;
  link.click();
  URL.revokeObjectURL(url);
}
