/**
 * Which pages need which kind of session, and where to send people who lack it.
 *
 * Pure functions with no Next or Supabase imports, so the proxy, the pages and the unit tests
 * all share one copy of the rules.
 */

/** "user": a Google account. "session": any session, anonymous demo sessions included. */
export type Access = "public" | "session" | "user";

/** What we know about the visitor before rendering: nothing, an anonymous session, or a user. */
export type SessionKind = "none" | "anonymous" | "user";

export const SIGN_IN_PATH = "/sign-in";
export const LIBRARY_PATH = "/app";
export const DEMO_PATH = "/demo";

/** The access a path needs. Everything not listed is public. */
export function accessFor(pathname: string): Access {
  if (pathname === LIBRARY_PATH || pathname.startsWith(`${LIBRARY_PATH}/`)) return "user";
  if (pathname === DEMO_PATH || pathname.startsWith(`${DEMO_PATH}/`)) return "session";
  return "public";
}

export function allows(access: Access, kind: SessionKind): boolean {
  if (access === "user") return kind === "user";
  if (access === "session") return kind !== "none";
  return true;
}

/**
 * A `?next=` value that is safe to redirect to: a path on this site, or the fallback.
 *
 * Without this check, `/sign-in?next=https://evil.example` would send someone off-site straight
 * after they signed in (an "open redirect"). `//host` and `/\host` are rejected too, because
 * browsers read both as a different host.
 */
export function safeNextPath(raw: string | null | undefined, fallback: string): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) {
    return fallback;
  }
  // Control characters (tabs, newlines) are stripped by URL parsers and can turn into `//`.
  if (/[\u0000-\u001f\u007f]/.test(raw)) return fallback;
  return raw;
}

/**
 * Where Google (by way of Supabase Auth) sends the visitor back to. The site comes from
 * NEXT_PUBLIC_SITE_URL, never from a hardcoded host; Auth only honours it if it is on the
 * redirect allow-list (supabase/config.toml locally, the dashboard for the hosted project).
 */
export function authCallbackUrl(site: string, next: string): string {
  return `${site.replace(/\/+$/, "")}/auth/callback?next=${encodeURIComponent(next)}`;
}

/**
 * Where "Try the demo" lands: the page the visitor was heading for if a demo session may see
 * it, otherwise the demo itself (an anonymous session cannot open the library).
 */
export function demoTargetFor(next: string): string {
  return accessFor(next.split(/[?#]/, 1)[0] ?? next) === "session" ? next : DEMO_PATH;
}

/** The sign-in page, remembering where the visitor was going. */
export function signInPathFor(next: string): string {
  return `${SIGN_IN_PATH}?next=${encodeURIComponent(next)}`;
}

/**
 * Where the proxy sends a visitor before the page renders, or null to let the request through.
 *
 * - A page they may not see: to sign-in, remembering where they were going.
 * - The sign-in page itself, for someone already signed in with Google: to their library.
 *   Anonymous visitors still see it, because that is where they upgrade to a Google account.
 */
export function redirectFor(pathname: string, search: string, kind: SessionKind): string | null {
  if (pathname === SIGN_IN_PATH && kind === "user") return LIBRARY_PATH;
  if (allows(accessFor(pathname), kind)) return null;
  return signInPathFor(`${pathname}${search}`);
}
