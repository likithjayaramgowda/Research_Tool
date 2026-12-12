"use client";

import { useEffect, useId, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  CONFIRMATION,
  confirms,
  DELETED_PATH,
  requestDeletion,
  SignInAgainError,
  waitUntilGone,
} from "@/lib/account/delete";
import { authCallbackUrl, LIBRARY_PATH } from "@/lib/auth/paths";
import { draft } from "@/lib/copy";
import { browserClient } from "@/lib/supabase/client";
import { siteUrl } from "@/lib/supabase/env";

/** What this browser remembered about the student. The theme and citation style can stay. */
const REMEMBERED = ["litlens.topic"];

/**
 * Asks for the words, asks for the deletion, waits for the worker to finish, then signs this
 * browser out and leaves the workspace for a page that says what happened.
 *
 * A sign-in older than 15 minutes is not enough: then it asks for a new one instead. The database
 * enforces that; the question asked on opening only saves the student typing for nothing.
 */
export function DeleteAccountDialog({
  open,
  email,
  onClose,
}: {
  open: boolean;
  email: string | null;
  onClose: () => void;
}) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  // Null until the database has said whether the sign-in is recent.
  const [recent, setRecent] = useState<boolean | null>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    let live = true;
    void browserClient()
      .rpc("signed_in_recently")
      .then(({ data, error }) => {
        // If it cannot be asked, show the form: the deletion itself is still checked.
        if (live) setRecent(error ? true : data === true);
      });
    return () => {
      live = false;
    };
  }, [open]);

  const close = () => {
    setTyped("");
    setFailed(false);
    setRecent(null);
    onClose();
  };

  const signInAgain = async () => {
    setBusy(true);
    setFailed(false);
    const { error } = await browserClient().auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: authCallbackUrl(siteUrl(), LIBRARY_PATH),
        // The chooser, pointed at this account: picking another would sign in to another library.
        queryParams: { prompt: "select_account", ...(email ? { login_hint: email } : {}) },
      },
    });
    // On success the browser is already leaving for Google.
    if (error) {
      setFailed(true);
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    setFailed(false);
    const auth = browserClient().auth;
    let gone = false;
    let token: string;
    try {
      const { data } = await auth.getSession();
      if (!data.session) throw new Error("no session");
      token = data.session.access_token;
      const { started } = await requestDeletion(token);
      // Not started means the worker picks it up later: there is nothing to wait for.
      if (started) gone = await waitUntilGone(() => auth.getUser(token));
    } catch (error) {
      if (error instanceof SignInAgainError) {
        setTyped("");
        setRecent(false);
      } else {
        setFailed(true);
      }
      setBusy(false);
      return;
    }
    await auth.signOut({ scope: "local" }).catch(() => {});
    for (const key of REMEMBERED) {
      try {
        window.localStorage.removeItem(key);
      } catch {
        // Storage can be switched off.
      }
    }
    // A full load, so nothing of the old session stays in memory.
    window.location.assign(gone ? DELETED_PATH : `${DELETED_PATH}?state=queued`);
  };

  return (
    <Dialog open={open} onOpenChange={(next) => !next && !busy && close()}>
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>{draft("Delete your account?")}</DialogTitle>
          <DialogDescription>
            {draft(
              "Every topic, paper, saved question and answer is deleted, and then your account. This can't be undone.",
            )}
          </DialogDescription>
        </DialogHeader>
        {email && (
          <p className="text-sm break-words">
            {draft("Signed in as")} {email}
          </p>
        )}
        {recent === null && (
          <p role="status" className="text-graphite text-sm">
            {draft("Checking your sign-in")}
          </p>
        )}
        {recent === false && (
          <div className="flex flex-col gap-4">
            <p className="text-sm">
              {draft(
                "To delete your account you need to have signed in within the last 15 minutes. Sign in again, then choose Delete my account once more.",
              )}
            </p>
            {failed && (
              <p role="alert" className="text-alert text-sm">
                {draft("Could not reach Google sign-in. Please try again.")}
              </p>
            )}
            <DialogFooter>
              <DialogClose render={<Button type="button" variant="outline" disabled={busy} />}>
                {draft("Cancel")}
              </DialogClose>
              <Button disabled={busy} onClick={() => void signInAgain()}>
                {draft("Sign in with Google again")}
              </Button>
            </DialogFooter>
          </div>
        )}
        {recent && (
          <form
            className="flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (confirms(typed) && !busy) void remove();
            }}
          >
            <div className="flex flex-col gap-2">
              <label htmlFor={id} className="text-sm font-semibold">
                {draft(`Type "${CONFIRMATION}" to confirm`)}
              </label>
              <Input
                id={id}
                value={typed}
                disabled={busy}
                onChange={(event) => setTyped(event.target.value)}
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
              />
            </div>
            <p role="status" className="text-graphite text-sm">
              {busy ? draft("Deleting your account and data. This can take a minute.") : null}
            </p>
            {failed && (
              <p role="alert" className="text-alert text-sm">
                {draft("That did not work. Try again.")}
              </p>
            )}
            <DialogFooter>
              <DialogClose render={<Button type="button" variant="outline" disabled={busy} />}>
                {draft("Cancel")}
              </DialogClose>
              <Button type="submit" disabled={busy || !confirms(typed)}>
                {draft("Delete my account")}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
