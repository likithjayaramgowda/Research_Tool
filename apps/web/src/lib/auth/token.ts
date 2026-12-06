import { browserClient } from "@/lib/supabase/client";

/** The signed-in or demo session's current access token, or null if there is no session. */
export async function accessToken(): Promise<string | null> {
  const { data } = await browserClient().auth.getSession();
  return data.session?.access_token ?? null;
}
