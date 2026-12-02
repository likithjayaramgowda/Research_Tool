/**
 * The variables a production build needs, and the check that stops a build without them.
 *
 * Why at build time: the request proxy throws on every page when a NEXT_PUBLIC_SUPABASE_*
 * variable is missing, and NEXT_PUBLIC_ values are baked in at build, so a deploy with a gap is
 * broken for everyone. Failing the build keeps the last good deployment live instead.
 *
 * Only Vercel's production builds are checked (VERCEL_ENV === "production"): the variables are
 * set for Production only, so preview, local and CI builds would otherwise always fail.
 */
export const REQUIRED_PRODUCTION_ENV = [
  "NEXT_PUBLIC_SUPABASE_URL",
  "NEXT_PUBLIC_SUPABASE_ANON_KEY",
  "NEXT_PUBLIC_SITE_URL",
  "NEXT_PUBLIC_SUPPORT_EMAIL",
  "TURNSTILE_SITE_KEY",
  "CRON_SECRET",
] as const;

type Env = Record<string, string | undefined>;

/** Names (never values) of required variables that are unset or blank; [] when not a production build. */
export function missingProductionEnv(env: Env): string[] {
  if (env.VERCEL_ENV !== "production") return [];
  return REQUIRED_PRODUCTION_ENV.filter((name) => (env[name] ?? "").trim() === "");
}

/** Throws a message naming each missing variable. Never includes a value. */
export function assertProductionEnv(env: Env): void {
  const missing = missingProductionEnv(env);
  if (missing.length === 0) return;
  throw new Error(
    `Production build stopped: ${missing.length} required environment variable(s) missing or empty: ` +
      `${missing.join(", ")}. Set them in Vercel (Production) and redeploy.`,
  );
}
