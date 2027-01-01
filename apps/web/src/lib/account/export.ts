/**
 * "Download my data" (slice 4.4): the student's topics, paper titles, paper cards, relevance verdicts, research gaps and saved
 * questions and answers, as one JSON file.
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
  /** What the student wrote they are researching (slice 3.2), if anything. */
  research_topic?: string | null;
}

/** A saved relevance verdict (slice 3.2). */
export interface RelevanceRow {
  paper_id: string;
  verdict: string;
  reason: string;
  topic: string;
}

/** The stated gaps found for one paper (slice 3.3). */
export interface StatedGapRow {
  paper_id: string;
  items: { quote: string; label: string; page_start?: number | null }[];
}

/** The ideas made for one topic (slice 3.3). */
export interface IdeaRow {
  collection_id: string;
  ideas: { idea: string; why: string; quotes: { quote: string }[] }[];
}

/** The extra things a topic holds beyond its papers and questions. */
export interface Extras {
  relevance?: RelevanceRow[];
  gaps?: StatedGapRow[];
  ideas?: IdeaRow[];
}

export interface PaperRow {
  id: string;
  collection_id: string;
  title: string | null;
  original_filename: string;
  created_at: string;
}

export interface MessageRow {
  collection_id: string;
  role: "user" | "assistant";
  content: string;
  /** Saved answers only: each sentence with the ids of the passages it cites. */
  answer: { text: string; citations: string[] }[] | null;
  created_at: string;
}

export interface ChunkRow {
  id: string;
  paper_id: string;
  page_start: number;
  page_end: number;
}

/** Where a sentence came from. All null if that paper has since been deleted. */
export interface Citation {
  paper: string | null;
  file_name: string | null;
  page_start: number | null;
  page_end: number | null;
}

export interface SavedQuestion {
  asked_at: string;
  question: string;
  /** Null if the question was saved but its answer could not be. */
  answer: string | null;
  /** The answer sentence by sentence, each with what it cites. */
  sentences: { text: string; citations: Citation[] }[];
}

/** A paper card as stored: its citations hold each sentence with the passages it cites. */
export interface CardRow {
  paper_id: string;
  created_at: string;
  citations: Record<string, { text: string; chunks: string[] }[] | undefined> | null;
}

const CARD_FIELDS = ["question", "method", "data", "findings", "limitations"] as const;

export interface ExportedCard {
  made_at: string;
  /** Each field is null when the card found nothing for it. */
  fields: Record<(typeof CARD_FIELDS)[number], { text: string; citations: Citation[] }[] | null>;
}

export interface DataExport {
  exported_at: string;
  topics: {
    name: string;
    created_at: string;
    papers: {
      title: string | null;
      file_name: string;
      added_at: string;
      /** The paper's card, or null if none was made. */
      card: ExportedCard | null;
      /** How well it fits the student's topic text, or null if it was never checked. */
      relevance: { label: string; reason: string; checked_against: string } | null;
      /** What its authors say is limited or left open: their own words, with a label. */
      stated_gaps: { quote: string; label: string; page: number | null }[] | null;
    }[];
    research_topic: string | null;
    /** Ideas LitLens suggested: not the authors'. Each rests on the quotes shown. */
    ideas_suggested_by_litlens: { idea: string; why: string; quotes: string[] }[] | null;
    saved_questions: SavedQuestion[];
  }[];
}

/** Questions and answers are saved as two rows, question first: put each pair together. */
export function pairMessages(
  rows: MessageRow[],
  cite: (chunkId: string) => Citation,
): SavedQuestion[] {
  const saved: SavedQuestion[] = [];
  for (const row of rows) {
    const last = saved.at(-1);
    if (row.role === "user") {
      saved.push({ asked_at: row.created_at, question: row.content, answer: null, sentences: [] });
    } else if (last && last.answer === null) {
      last.answer = row.content;
      last.sentences = (row.answer ?? []).map((sentence) => ({
        text: sentence.text,
        citations: sentence.citations.map(cite),
      }));
    }
  }
  return saved;
}

/** The passage ids a card cites, for reading their pages. */
export function cardChunkIds(cards: CardRow[]): string[] {
  return cards.flatMap((card) =>
    CARD_FIELDS.flatMap((f) => (card.citations?.[f] ?? []).flatMap((s) => s.chunks ?? [])),
  );
}

export function exportedCard(
  row: CardRow | undefined,
  cite: (chunkId: string) => Citation,
): ExportedCard | null {
  if (!row) return null;
  const fields = {} as ExportedCard["fields"];
  for (const f of CARD_FIELDS) {
    const sentences = row.citations?.[f] ?? [];
    fields[f] = sentences.length
      ? sentences.map((s) => ({ text: s.text, citations: (s.chunks ?? []).map(cite) }))
      : null;
  }
  return { made_at: row.created_at, fields };
}

/** Turns a cited passage's id into its paper's title and pages. */
export function citer(papers: PaperRow[], chunks: ChunkRow[]): (chunkId: string) => Citation {
  const byChunk = new Map(chunks.map((chunk) => [chunk.id, chunk]));
  const byPaper = new Map(papers.map((paper) => [paper.id, paper]));
  return (chunkId) => {
    const chunk = byChunk.get(chunkId);
    const paper = chunk && byPaper.get(chunk.paper_id);
    if (!chunk || !paper) {
      return { paper: null, file_name: null, page_start: null, page_end: null };
    }
    return {
      paper: paper.title,
      file_name: paper.original_filename,
      page_start: chunk.page_start,
      page_end: chunk.page_end,
    };
  };
}

export function buildExport(
  topics: TopicRow[],
  papers: PaperRow[],
  messages: MessageRow[],
  chunks: ChunkRow[],
  now: Date,
  cards: CardRow[] = [],
  extras: Extras = {},
): DataExport {
  const cite = citer(papers, chunks);
  const verdictOf = new Map((extras.relevance ?? []).map((r) => [r.paper_id, r]));
  const gapsOf = new Map((extras.gaps ?? []).map((g) => [g.paper_id, g]));
  const ideasOf = new Map((extras.ideas ?? []).map((i) => [i.collection_id, i]));
  const cardOf = new Map(cards.map((card) => [card.paper_id, card]));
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
          card: exportedCard(cardOf.get(paper.id), cite),
          relevance: verdictFromExtras(verdictOf.get(paper.id)),
          stated_gaps:
            gapsOf.get(paper.id)?.items.map((item) => ({
              quote: item.quote,
              label: item.label,
              page: item.page_start ?? null,
            })) ?? null,
        })),
      research_topic: topic.research_topic ?? null,
      ideas_suggested_by_litlens:
        ideasOf.get(topic.id)?.ideas.map((i) => ({
          idea: i.idea,
          why: i.why,
          quotes: i.quotes.map((q) => q.quote),
        })) ?? null,
      saved_questions: pairMessages(
        messages.filter((m) => m.collection_id === topic.id),
        cite,
      ),
    })),
  };
}

function verdictFromExtras(row: RelevanceRow | undefined) {
  return row ? { label: row.verdict, reason: row.reason, checked_against: row.topic } : null;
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
/** Passage ids asked for at once: they travel in the address, which has a limit. */
export const IDS_PER_READ = 100;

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
      .select("id,name,created_at,research_topic")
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
    ? await inMyTopics<PaperRow>("papers", "id,collection_id,title,original_filename,created_at")
    : [];
  const messages = ids.length
    ? await inMyTopics<MessageRow>("messages", "collection_id,role,content,answer,created_at")
    : [];
  const cards: CardRow[] = [];
  // Cards have no collection column: they are read by paper, in pages of ids.
  for (let from = 0; from < papers.length; from += IDS_PER_READ) {
    cards.push(
      ...rows<CardRow>(
        await client
          .from("paper_cards")
          .select("paper_id,created_at,citations")
          .in(
            "paper_id",
            papers.slice(from, from + IDS_PER_READ).map((paper) => paper.id),
          ),
      ),
    );
  }
  const extras: Extras = { relevance: [], gaps: [], ideas: [] };
  // These have no collection column either (except ideas): read by paper, in pages of ids.
  for (let from = 0; from < papers.length; from += IDS_PER_READ) {
    const byPaper = papers.slice(from, from + IDS_PER_READ).map((paper) => paper.id);
    extras.relevance?.push(
      ...rows<RelevanceRow>(
        await client
          .from("relevance")
          .select("paper_id,verdict,reason,topic")
          .in("paper_id", byPaper),
      ),
    );
    extras.gaps?.push(
      ...rows<StatedGapRow>(
        await client.from("stated_gaps").select("paper_id,items").in("paper_id", byPaper),
      ),
    );
  }
  if (ids.length) {
    extras.ideas = rows<IdeaRow>(
      await client.from("gap_ideas").select("collection_id,ideas").in("collection_id", ids),
    );
  }
  const cited = [
    ...new Set([
      ...messages.flatMap((m) => (m.answer ?? []).flatMap((sentence) => sentence.citations)),
      ...cardChunkIds(cards),
    ]),
  ];
  const chunks: ChunkRow[] = [];
  // Row-level security decides which of these can be seen: only this student's and the demo's,
  // and a citation is matched only against this student's own papers.
  for (let from = 0; from < cited.length; from += IDS_PER_READ) {
    chunks.push(
      ...rows<ChunkRow>(
        await client
          .from("chunks")
          .select("id,paper_id,page_start,page_end")
          .in("id", cited.slice(from, from + IDS_PER_READ)),
      ),
    );
  }
  return buildExport(topics, papers, messages, chunks, now, cards, extras);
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
