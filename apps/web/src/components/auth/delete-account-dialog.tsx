"use client";

import { useId, useState } from "react";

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
  waitUntilGone,
} from "@/lib/account/delete";
import { draft } from "@/lib/copy";
import { browserClient } from "@/lib/supabase/client";

/** What this browser remembered about the student. The theme and citation style can stay. */
const REMEMBERED = ["litlens.topic"];

/**
 * Asks for the words, asks for the deletion, waits for the worker to finish, then signs this
 * browser out and leaves the workspace for a page that says what happened.
 */
export function DeleteAccountDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const id = useId();

  const close = () => {
    setTyped("");
    setFailed(false);
    onClose();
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
    } catch {
      setFailed(true);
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
      </DialogContent>
    </Dialog>
  );
}
