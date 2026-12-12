"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { collectData, saveFile } from "@/lib/account/export";
import { questionsLeftText } from "@/lib/auth/activity";
import { LIBRARY_PATH, signInPathFor } from "@/lib/auth/paths";
import { draft } from "@/lib/copy";
import { browserClient } from "@/lib/supabase/client";
import { DeleteAccountDialog } from "./delete-account-dialog";
import { useSession } from "./session-provider";

/**
 * Today's remaining questions and the account menu, in the workspace header.
 *
 * A signed-in student can also download their data or delete their account (R14).
 *
 * A demo visitor is offered Google sign-in (which upgrades this same session) and sign-out.
 * Sign-out submits a plain form to /auth/sign-out, a POST that clears the session on the server
 * and in the browser in one response; a menu item cannot hold a form, so it submits a hidden one.
 */
export function AccountMenu() {
  const session = useSession();
  const signOut = useRef<HTMLFormElement>(null);
  const [deleting, setDeleting] = useState(false);
  if (!session) return null;
  const { viewer, allowance } = session;
  const label = viewer.isAnonymous ? "Demo session" : (viewer.name ?? viewer.email ?? "Account");

  const download = async () => {
    try {
      saveFile(await collectData(browserClient(), viewer.userId));
    } catch {
      toast.error(draft("Your data could not be downloaded. Try again."));
    }
  };

  return (
    <>
      {allowance ? (
        <span className="text-graphite text-xs" data-testid="allowance">
          {questionsLeftText(allowance)}
        </span>
      ) : (
        // The allowance arrives a moment after the page. Without a place held for it, the header
        // gains a row when it lands on a phone and the whole desk jumps down (layout shift).
        <span className="invisible text-xs" aria-hidden data-testid="allowance-pending">
          10 questions left today
        </span>
      )}
      <DropdownMenu>
        <DropdownMenuTrigger
          render={<Button variant="outline" size="sm" className="max-w-48" />}
          aria-label={`Account: ${label}`}
          data-testid="account-menu"
        >
          <span className="truncate">{label}</span>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-48">
          {viewer.isAnonymous && (
            <DropdownMenuItem render={<Link href={signInPathFor(LIBRARY_PATH)} />}>
              Sign in with Google
            </DropdownMenuItem>
          )}
          {!viewer.isAnonymous && (
            <>
              <DropdownMenuItem onClick={() => void download()}>
                {draft("Download my data")}
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => setDeleting(true)}>
                {draft("Delete my account")}
              </DropdownMenuItem>
            </>
          )}
          <DropdownMenuItem onClick={() => signOut.current?.requestSubmit()}>
            Sign out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <form ref={signOut} action="/auth/sign-out" method="post" hidden />
      {!viewer.isAnonymous && (
        <DeleteAccountDialog
          open={deleting}
          email={viewer.email ?? null}
          onClose={() => setDeleting(false)}
        />
      )}
    </>
  );
}
