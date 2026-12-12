/**
 * "Delete my account" (R14), the browser's side. The API records the request and pokes the worker;
 * the account is gone once Supabase Auth no longer knows the user, so that is what is waited for.
 */

/** What the student types. The API checks the same words (api/app/account.py). */
export const CONFIRMATION = "delete my account";

export const confirms = (typed: string): boolean => typed.trim().toLowerCase() === CONFIRMATION;

/** Where the signed-out visitor lands. `?state=queued` if the worker had not finished yet. */
export const DELETED_PATH = "/account-deleted";

/**
 * The API's own refusal here. The dialog cannot cause it (its button waits for the words), so it
 * shares the one "that did not work" sentence.
 */
export const isAccountCode = (code: string): boolean =>
  code === "confirmation_needed" || code === "sign_in_again";

export class DeletionError extends Error {}

/** The database wants a sign-in from the last 15 minutes (public.signed_in_recently). */
export class SignInAgainError extends DeletionError {}

export async function requestDeletion(
  accessToken: string,
  send: typeof fetch = fetch,
): Promise<{ started: boolean }> {
  const response = await send("/api/v1/account/delete", {
    method: "POST",
    headers: { Authorization: `Bearer ${accessToken}`, "Content-Type": "application/json" },
    body: JSON.stringify({ confirm: CONFIRMATION }),
  });
  const answer = (await response.json().catch(() => null)) as {
    started?: boolean;
    detail?: { code?: unknown };
  } | null;
  if (answer?.detail?.code === "sign_in_again") throw new SignInAgainError();
  if (!response.ok) throw new DeletionError(`the request answered ${response.status}`);
  return { started: answer?.started === true };
}

/** What `supabase.auth.getUser()` answered, as much of it as matters here. */
export interface UserAnswer {
  error: { code?: string } | null;
}

/**
 * Is the account gone? Only Auth saying "there is no such user" counts. A network fault, an ended
 * session or any other error is not a deletion.
 */
export function isGone({ error }: UserAnswer): boolean {
  return error?.code === "user_not_found";
}

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Asks until the account is gone or the time is up. True if it is gone. */
export async function waitUntilGone(
  ask: () => Promise<UserAnswer>,
  { tries = 30, every = 2000, wait = pause } = {},
): Promise<boolean> {
  for (let attempt = 0; attempt < tries; attempt += 1) {
    const answer = await ask().catch(() => ({ error: null }));
    if (isGone(answer)) return true;
    if (attempt < tries - 1) await wait(every);
  }
  return false;
}
