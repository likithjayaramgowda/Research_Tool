/**
 * Reads what the viewer needs, with the visitor's own session: the PDF through a short-lived
 * signed URL, and the boxes stored with a cited passage.
 *
 * Nothing here decides who may read what. Row-level security does, on the paper's row and again on
 * the stored file when the URL is signed: your own papers, plus the demo for everyone (D31).
 */
import type { SupabaseClient } from "@supabase/supabase-js";

import type { StoredBox } from "./highlight";

export const PAPERS_BUCKET = "papers";
/** Long enough to start one download, which happens at once. */
export const URL_SECONDS = 60;

export interface PaperFile {
  title: string;
  data: Uint8Array;
}

/** "not_found": no such paper for this visitor, or no stored file. */
export class SourceError extends Error {
  constructor(readonly code: "not_found" | "unavailable") {
    super(code);
    this.name = "SourceError";
  }
}

export async function readPaperFile(
  client: SupabaseClient,
  paperId: string,
  fetcher: typeof fetch = fetch,
): Promise<PaperFile> {
  const { data: paper, error } = await client
    .from("papers")
    .select("title, original_filename, storage_path")
    .eq("id", paperId)
    .maybeSingle();
  if (error) throw new SourceError("unavailable");
  if (!paper) throw new SourceError("not_found");
  const signed = await client.storage
    .from(PAPERS_BUCKET)
    .createSignedUrl(paper.storage_path as string, URL_SECONDS);
  if (signed.error || !signed.data) throw new SourceError("not_found");
  const response = await fetcher(signed.data.signedUrl).catch(() => null);
  if (!response?.ok) throw new SourceError("unavailable");
  return {
    title: (paper.title as string | null) || (paper.original_filename as string),
    data: new Uint8Array(await response.arrayBuffer()),
  };
}

/** Only well-formed boxes: anything else would be painted somewhere it does not belong. */
export function toBoxes(value: unknown): StoredBox[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry) => {
    const { page, x0, y0, x1, y1 } = (entry ?? {}) as Record<string, unknown>;
    const fraction = (n: unknown): n is number => typeof n === "number" && n >= 0 && n <= 1;
    if (!Number.isInteger(page) || ![x0, y0, x1, y1].every(fraction)) return [];
    const box = { page, x0, y0, x1, y1 } as StoredBox;
    return box.x1 > box.x0 && box.y1 > box.y0 ? [box] : [];
  });
}

/** The passage's stored boxes, or none: the text can still be matched without them. */
export async function readBoxes(client: SupabaseClient, chunkId: string): Promise<StoredBox[]> {
  const { data, error } = await client
    .from("chunks")
    .select("bboxes")
    .eq("id", chunkId)
    .maybeSingle();
  return error || !data ? [] : toBoxes(data.bboxes);
}

/**
 * The last few files opened on this page, so moving between citations does not download a paper
 * again. Keyed by who asked, and gone when the page is.
 */
export function fileCache(read: (paperId: string) => Promise<PaperFile>, keep = 3) {
  const held = new Map<string, Promise<PaperFile>>();
  return (viewer: string, paperId: string): Promise<PaperFile> => {
    const key = `${viewer}/${paperId}`;
    const found = held.get(key) ?? read(paperId);
    held.delete(key);
    held.set(key, found);
    while (held.size > keep) held.delete(held.keys().next().value as string);
    found.catch(() => held.delete(key)); // a failure is tried again next time
    return found;
  };
}
