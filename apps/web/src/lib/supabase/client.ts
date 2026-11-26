"use client";

import { createBrowserClient } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";

import { supabaseAnonKey, supabaseUrl } from "./env";

let client: SupabaseClient | undefined;

/**
 * The Supabase client for code running in the browser.
 *
 * One per tab: @supabase/ssr keeps the session in cookies (not localStorage), so the server
 * sees the same session the browser has. Making a second client would start a second token
 * refresher, and two refreshers racing on one single-use refresh token is a classic source of
 * "random" sign-outs.
 */
export function browserClient(): SupabaseClient {
  client ??= createBrowserClient(supabaseUrl(), supabaseAnonKey());
  return client;
}
