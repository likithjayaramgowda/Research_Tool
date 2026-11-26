import "server-only";

import { createServerClient } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";
import { cookies } from "next/headers";

import { supabaseAnonKey, supabaseUrl } from "./env";

/**
 * A Supabase client for Server Components and Route Handlers, acting as the visitor.
 *
 * It reads the session from the request's cookies and sends the visitor's own JWT, so
 * row-level security applies exactly as it does in the browser. It never holds the
 * service-role key (D22).
 *
 * Create one per request; never share it between requests, or one visitor's session could
 * leak into another's.
 */
export async function serverClient(): Promise<SupabaseClient> {
  const cookieStore = await cookies();
  return createServerClient(supabaseUrl(), supabaseAnonKey(), {
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(cookiesToSet) {
        try {
          for (const { name, value, options } of cookiesToSet) {
            cookieStore.set(name, value, options);
          }
        } catch {
          // Server Components cannot set cookies; only Route Handlers and Server Actions can.
          // That is fine: the proxy refreshes the session before any page renders, so a page
          // never needs to write a new token itself.
        }
      },
    },
  });
}
