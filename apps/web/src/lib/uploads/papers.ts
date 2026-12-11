import type { SupabaseClient } from "@supabase/supabase-js";

export type LibraryStatus =
  "uploading" | "uploaded" | "reading" | "parsing" | "chunking" | "embedding" | "ready" | "failed";

/** One of the visitor's own papers, as the library lists it. */
export interface LibraryPaper {
  id: string;
  /** The topic it is in (D40). */
  topicId: string;
  fileName: string;
  title: string | null;
  status: LibraryStatus;
  size: number;
  /** 0 to 100 through the stages. */
  progress: number;
  /** Why it failed, as a code (processing.ts has the sentences). */
  error: string | null;
}

/**
 * The visitor's own papers, oldest first, read straight from the database with their session.
 *
 * Row-level security would also return the demo's papers (D31), so the owner filter is what
 * keeps the shared demo out of someone's library.
 */
export async function listOwnPapers(
  client: SupabaseClient,
  userId: string,
): Promise<LibraryPaper[]> {
  const { data, error } = await client
    .from("papers")
    .select(
      "id, collection_id, original_filename, title, status, progress, error, file_size_bytes, collections!inner(owner_id)",
    )
    .eq("collections.owner_id", userId)
    .order("created_at")
    .order("id");
  if (error) throw error;
  return data.map((row) => ({
    id: row.id as string,
    topicId: row.collection_id as string,
    fileName: row.original_filename as string,
    title: (row.title as string | null) || null,
    status: row.status as LibraryStatus,
    size: Number(row.file_size_bytes),
    progress: Number(row.progress ?? 0),
    error: (row.error as string | null) || null,
  }));
}
