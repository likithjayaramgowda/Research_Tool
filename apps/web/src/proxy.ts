import { createServerClient } from "@supabase/ssr";
import { type NextRequest, NextResponse } from "next/server";

import { redirectFor } from "@/lib/auth/paths";
import { sessionKind, viewerFromClaims } from "@/lib/auth/viewer";
import { supabaseAnonKey, supabaseUrl } from "@/lib/supabase/env";

/**
 * Runs before every page request (Next 16 calls middleware "proxy"). Two jobs:
 *
 * 1. Keep the session fresh. Access tokens live an hour. When one has expired, the refresh
 *    happens here, once per navigation, and the new cookies are written onto BOTH the request
 *    (so the page about to render sees the new token) and the response (so the browser stores
 *    it). Missing either half gives the intermittent sign-outs that look like random bugs: the
 *    single-use refresh token gets spent and the browser never learns its replacement.
 * 2. Send visitors without the right session to sign-in before the page renders. The pages
 *    check again on the server, and row-level security is the real boundary; this is the fast,
 *    friendly first line.
 */
export async function proxy(request: NextRequest) {
  let response = NextResponse.next({ request });
  // Cache headers @supabase/ssr asks for whenever it sets auth cookies, so a CDN never caches a
  // response carrying someone's fresh session and hands it to someone else.
  let cacheHeaders: Record<string, string> = {};

  const supabase = createServerClient(supabaseUrl(), supabaseAnonKey(), {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet, headers) {
        for (const { name, value } of cookiesToSet) request.cookies.set(name, value);
        response = NextResponse.next({ request });
        for (const { name, value, options } of cookiesToSet) {
          response.cookies.set(name, value, options);
        }
        cacheHeaders = headers;
        for (const [key, value] of Object.entries(headers)) response.headers.set(key, value);
      },
    },
  });

  // Do not put code between creating the client and this call. getClaims() verifies the access
  // token (asking Auth if it cannot check the signature locally) and refreshes it if expired.
  // getSession() would trust the cookie without checking it, which a server must never do.
  const { data } = await supabase.auth.getClaims();
  const kind = sessionKind(viewerFromClaims(data?.claims));

  const target = redirectFor(request.nextUrl.pathname, request.nextUrl.search, kind);
  if (target) {
    const redirect = NextResponse.redirect(new URL(target, request.url));
    // Carry any refreshed (or cleared) cookies over, or the redirect would drop them.
    for (const cookie of response.cookies.getAll()) redirect.cookies.set(cookie);
    for (const [key, value] of Object.entries(cacheHeaders)) redirect.headers.set(key, value);
    return redirect;
  }
  return response;
}

export const config = {
  // Every page, but not Next's own files, images, fonts, the auth endpoints (which manage
  // their cookies themselves) or the API (which takes a bearer token, not cookies).
  matcher: [
    "/((?!_next/static|_next/image|favicon\\.ico|fonts/|auth/|api/|pdfjs/|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico|woff2?)$).*)",
  ],
};
