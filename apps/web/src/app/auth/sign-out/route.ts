import { type NextRequest, NextResponse } from "next/server";

import { serverClient } from "@/lib/supabase/server";

/**
 * Signs the visitor out, on the server and in the browser at once.
 *
 * - Server: Auth revokes this session's refresh token, so a copied cookie stops working too.
 *   `scope: "local"` ends only this session; the visitor stays signed in on their other devices.
 * - Browser: the same call clears the session cookies on this response.
 *
 * It is a POST from a plain form, so the browser does a full page load afterwards. That throws
 * away the in-memory browser client along with any state it held, which a client-side
 * `signOut()` followed by a soft navigation would not.
 *
 * Only POST: a GET sign-out could be triggered by any image tag on any page.
 */
export async function POST(request: NextRequest) {
  const supabase = await serverClient();
  await supabase.auth.signOut({ scope: "local" });
  // 303 turns the POST into a GET of the home page.
  return NextResponse.redirect(new URL("/", request.nextUrl.origin), { status: 303 });
}
