/**
 * Public configuration the browser and the server both need.
 *
 * `NEXT_PUBLIC_` values are copied into the JavaScript bundle at build time, which is fine for
 * these: the Supabase URL and anon key are public by design (row-level security is what protects
 * data), and the site URL is just where the app lives. Next only inlines a variable when it is
 * written out in full (`process.env.NEXT_PUBLIC_X`), so each one is read by name below.
 */

function required(name: string, value: string | undefined): string {
  if (!value) {
    throw new Error(
      `${name} is not set. Copy the names from .env.example into apps/web/.env.local ` +
        "and fill them in (`supabase status` prints the local URL and anon key).",
    );
  }
  return value;
}

export function supabaseUrl(): string {
  return required("NEXT_PUBLIC_SUPABASE_URL", process.env.NEXT_PUBLIC_SUPABASE_URL);
}

export function supabaseAnonKey(): string {
  return required("NEXT_PUBLIC_SUPABASE_ANON_KEY", process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY);
}

/** Where the app is served, without a trailing slash. Slice 0.5 sets the deployed value. */
export function siteUrl(): string {
  return required("NEXT_PUBLIC_SITE_URL", process.env.NEXT_PUBLIC_SITE_URL).replace(/\/+$/, "");
}
