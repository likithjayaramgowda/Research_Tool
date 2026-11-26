import { type NextRequest, NextResponse } from "next/server";

import { LIBRARY_PATH, SIGN_IN_PATH, safeNextPath } from "@/lib/auth/paths";
import { serverClient } from "@/lib/supabase/server";

/**
 * Where Google sends people back, by way of Supabase Auth.
 *
 * Supabase uses the PKCE flow: the browser stored a secret "code verifier" in a cookie before
 * leaving for Google, and Auth hands us a one-time `code`. Exchanging the two for a session
 * here, on the server, writes the session cookies onto this response.
 *
 * The same route finishes both a fresh Google sign-in and an anonymous demo session being
 * linked to Google (the user id stays the same; see slice 0.4, part 3).
 */
export async function GET(request: NextRequest) {
  const url = request.nextUrl;
  const next = safeNextPath(url.searchParams.get("next"), LIBRARY_PATH);

  const failed = (reason: string) => {
    const target = new URL(SIGN_IN_PATH, url.origin);
    target.searchParams.set("next", next);
    target.searchParams.set("error", reason);
    return NextResponse.redirect(target);
  };

  // Auth reports a refused sign-in or link as query parameters. The one worth naming:
  // identity_already_exists, when an anonymous visitor links a Google account that already
  // has a LitLens library. The sign-in page then offers a plain sign-in instead of a link.
  const errorCode = url.searchParams.get("error_code") ?? url.searchParams.get("error");
  if (errorCode) return failed(errorCode === "identity_already_exists" ? errorCode : "oauth");

  const code = url.searchParams.get("code");
  if (!code) return failed("oauth");

  const supabase = await serverClient();
  const { error } = await supabase.auth.exchangeCodeForSession(code);
  if (error) return failed("oauth");

  return NextResponse.redirect(new URL(next, url.origin));
}
