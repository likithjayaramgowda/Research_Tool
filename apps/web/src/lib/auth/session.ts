import "server-only";

import { connection } from "next/server";

import { serverClient } from "@/lib/supabase/server";
import { type Viewer, viewerFromClaims } from "./viewer";

/**
 * The visitor, read and verified on the server for this request, or null.
 *
 * getClaims() checks the access token's signature (asking Auth when it cannot check it
 * locally). getSession() would hand back whatever the cookie says without checking, which is
 * fine for display in the browser but never for a decision on the server.
 */
export async function currentViewer(): Promise<Viewer | null> {
  // Cache Components: say plainly that this runs per request. The Supabase client reads the
  // clock (token expiry), which Next refuses during prerendering unless the render has opted in.
  await connection();
  const supabase = await serverClient();
  const { data } = await supabase.auth.getClaims();
  return viewerFromClaims(data?.claims);
}
