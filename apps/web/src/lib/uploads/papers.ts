import type { SupabaseClient } from "@supabase/supabase-js";

export type LibraryStatus = "uploading" | "uploaded" | "reading" | "ready" | "failed";

/** One of the visitor's own papers, as the library lists it. */
export interface LibraryPaper {
  id: string;
  fileName: string;
  title: string | null;
  status: LibraryStatus;
  size: number;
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
    .select("id, original_filename, title, status, file_size_bytes, collections!inner(owner_id)")
    .eq("collections.owner_id", userId)
    .order("created_at")
    .order("id");
  if (error) throw error;
  return data.map((row) => ({
    id: row.id as string,
    fileName: row.original_filename as string,
    title: (row.title as string | null) || null,
    status: row.status as LibraryStatus,
    size: Number(row.file_size_bytes),
  }));
}
