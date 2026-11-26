import type { SessionKind } from "./paths";

/**
 * The few facts about the signed-in visitor that the UI needs, and nothing more.
 *
 * Built from the session's JWT claims alone. It deliberately never reads `profiles`: anonymous
 * demo sessions have no profile row (D21), so any code that needed one would break for exactly
 * the visitors the demo is for.
 */
export interface Viewer {
  userId: string;
  /** Supabase's id for this sign-in, so "once per session" work can be keyed on it. */
  sessionId: string;
  isAnonymous: boolean;
  /** For the account menu. Null for anonymous sessions, which have neither name nor email. */
  name: string | null;
  email: string | null;
}

/** The claims Supabase puts in its access tokens that we read. Everything is optional here. */
export interface SessionClaims {
  sub?: unknown;
  session_id?: unknown;
  is_anonymous?: unknown;
  email?: unknown;
  user_metadata?: unknown;
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

/** A Viewer from verified JWT claims, or null if they do not describe a session. */
export function viewerFromClaims(claims: SessionClaims | null | undefined): Viewer | null {
  const userId = text(claims?.sub);
  const sessionId = text(claims?.session_id);
  if (!claims || !userId || !sessionId) return null;
  const isAnonymous = claims.is_anonymous === true;
  const metadata =
    typeof claims.user_metadata === "object" && claims.user_metadata !== null
      ? (claims.user_metadata as Record<string, unknown>)
      : {};
  return {
    userId,
    sessionId,
    isAnonymous,
    // Google's sign-in fills full_name (and name). An anonymous session that was linked to Google
    // keeps its old, empty metadata, so the email is the fallback.
    name: isAnonymous ? null : (text(metadata.full_name) ?? text(metadata.name)),
    email: isAnonymous ? null : text(claims.email),
  };
}

export function sessionKind(viewer: Viewer | null): SessionKind {
  if (!viewer) return "none";
  return viewer.isAnonymous ? "anonymous" : "user";
}
