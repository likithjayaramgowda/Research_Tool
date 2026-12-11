/**
 * The demo library as a visitor reads it: its papers, the licence of each, and the questions
 * that have a prepared answer. Everything comes from the database with the visitor's own session
 * (row-level security lets every session read the demo, D21); only the licence comes from the
 * list the worker adds papers from (papers.json).
 */
import type { SupabaseClient } from "@supabase/supabase-js";

import { type WirePaper, toPaper } from "@/lib/questions/wire";
import type { Paper } from "@/lib/types";
import listed from "./papers.json";

/** The first demo topic (D40): a fixed id, written into the first migration. */
export const DEMO_COLLECTION_ID = "00000000-0000-0000-0000-0000000000de";

/** What CC BY asks to be shown beside the title and authors: where it came from, and the licence. */
export interface Attribution {
  arxivUrl: string;
  licenceUrl: string;
}

export interface DemoPaper extends Paper {
  /** Absent for a paper that is not on the list: no licence is ever assumed. */
  attribution?: Attribution;
}

/** The licence and source of a demo paper, found by the file name the worker gave it. */
export function attributionFor(fileName: string): Attribution | undefined {
  const entry = listed.find((p) => `${p.arxiv_id}${p.version}.pdf` === fileName);
  return entry
    ? {
        arxivUrl: `https://arxiv.org/abs/${entry.arxiv_id}${entry.version}`,
        licenceUrl: entry.licence_url,
      }
    : undefined;
}

/** A demo topic's readable papers, by title. */
export async function listDemoPapers(
  client: SupabaseClient,
  topicId: string = DEMO_COLLECTION_ID,
): Promise<DemoPaper[]> {
  const { data, error } = await client
    .from("papers")
    .select(
      "id, title, authors, year, journal, volume, issue, page_range, doi, publisher, page_count, arxiv_id, original_filename",
    )
    .eq("collection_id", topicId)
    .eq("status", "ready")
    .order("title");
  if (error) throw error;
  return data.map((row) => ({
    ...toPaper(row as unknown as WirePaper),
    attribution: attributionFor(row.original_filename as string),
  }));
}

/** A topic's questions with a prepared answer, in the order they were published. */
export async function listSuggestedQuestions(
  client: SupabaseClient,
  topicId: string = DEMO_COLLECTION_ID,
): Promise<string[]> {
  const { data, error } = await client
    .from("demo_answers")
    .select("question, position")
    .eq("collection_id", topicId)
    .order("position");
  if (error) throw error;
  return data.map((row) => row.question as string);
}
