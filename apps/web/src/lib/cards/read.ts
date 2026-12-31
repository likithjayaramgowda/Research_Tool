/**
 * Reading the saved cards of some papers, with the visitor's own session: row-level security
 * decides what exists for them (their own papers, and the demo's).
 */
import type { SupabaseClient } from "@supabase/supabase-js";

import { type WirePaper, type WireSource, toPaper, toPassage } from "@/lib/questions/wire";
import type { Paper, Passage } from "@/lib/types";
import { type CardData, hasText } from "./types";
import { cardFromRow } from "./wire";

/** Passage ids asked for at once: they travel in the address, which has a limit. */
export const IDS_PER_READ = 100;

const PAPER_COLUMNS =
  "id, title, authors, year, journal, volume, issue, page_range, doi, publisher, page_count, arxiv_id";

export interface CardBundle {
  cards: CardData[];
  /** The papers cited, and the papers asked for, with the metadata the citation styles use. */
  papers: Paper[];
  /** Every passage the cards cite, so a chip can open it. */
  passages: Passage[];
}

export function none(): CardBundle {
  return { cards: [], papers: [], passages: [] };
}

function rows<T>(reply: { data: unknown; error: unknown }): T[] {
  if (reply.error || !Array.isArray(reply.data)) throw new Error("the cards could not be read");
  return reply.data as T[];
}

/** Does this demo topic have any card with something citable? One read, and no paper list. */
export async function demoTopicHasCards(client: SupabaseClient, topicId: string): Promise<boolean> {
  const found = rows<{ paper_id: string; citations: unknown; left_out: unknown; checked: unknown }>(
    await client
      .from("paper_cards")
      .select("paper_id, citations, left_out, checked, papers!inner(collection_id)")
      .eq("papers.collection_id", topicId),
  );
  return found.map(cardFromRow).some(hasText);
}

/** The cards of these papers, the papers themselves, and the passages the cards cite. */
export async function loadCards(client: SupabaseClient, paperIds: string[]): Promise<CardBundle> {
  if (paperIds.length === 0) return none();
  const found = rows<{ paper_id: string; citations: unknown; left_out: unknown; checked: unknown }>(
    await client
      .from("paper_cards")
      .select("paper_id, citations, left_out, checked")
      .in("paper_id", paperIds),
  );
  // A row with nothing citable in it (an old sample, say) is no card: the paper is shown without one.
  const cards = found.map(cardFromRow).filter(hasText);
  if (cards.length === 0) return none();
  const cited = [
    ...new Set(
      cards.flatMap((c) => Object.values(c.fields).flatMap((f) => f.flatMap((s) => s.citations))),
    ),
  ];
  const passages: Passage[] = [];
  for (let from = 0; from < cited.length; from += IDS_PER_READ) {
    const chunks = rows<WireSource>(
      await client
        .from("chunks")
        .select("chunk_id:id, paper_id, section, page_start, page_end, text")
        .in("id", cited.slice(from, from + IDS_PER_READ)),
    );
    passages.push(...chunks.map(toPassage));
  }
  const papers: Paper[] = [];
  for (let from = 0; from < paperIds.length; from += IDS_PER_READ) {
    const part = rows<WirePaper>(
      await client
        .from("papers")
        .select(PAPER_COLUMNS)
        .in("id", paperIds.slice(from, from + IDS_PER_READ)),
    );
    papers.push(...part.map(toPaper));
  }
  return { cards, papers, passages };
}
