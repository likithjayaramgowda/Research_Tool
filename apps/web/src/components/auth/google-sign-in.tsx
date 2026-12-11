"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { authCallbackUrl } from "@/lib/auth/paths";
import { browserClient } from "@/lib/supabase/client";
import { siteUrl } from "@/lib/supabase/env";
import { draft } from "@/lib/copy";

interface GoogleSignInProps {
  /** Where to land after signing in, already checked by safeNextPath. */
  next: string;
  /**
   * "link": the visitor holds an anonymous demo session, so attach Google to that same user
   * (the id, and anything metered against it, carries over; the profile trigger fires).
   * "sign-in": a fresh Google sign-in. Also used when linking was refused because that Google
   * account already has a library: the demo session is then simply replaced.
   * null: not known yet, so the button waits.
   */
  mode: "sign-in" | "link" | null;
}

/**
 * "Continue with Google". Supabase builds the Google URL and the browser leaves for it.
 *
 * No `scopes` option is passed, on purpose: Supabase then asks Google for `email profile` only,
 * inside the basic scopes D6 allows. Asking for anything more would mean Google re-verifying the
 * app, so a test checks the scopes on every CI run.
 */
export function GoogleSignIn({ next, mode }: GoogleSignInProps) {
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);

  const start = async () => {
    if (!mode) return;
    setPending(true);
    setFailed(false);
    const auth = browserClient().auth;
    const options = {
      redirectTo: authCallbackUrl(siteUrl(), next),
      // Always show Google's account chooser. Without it, a visitor who signed out of LitLens but
      // not out of Google is approved again at once, which looks like never having signed out.
      queryParams: { prompt: "select_account" },
    };
    const { error } =
      mode === "link"
        ? await auth.linkIdentity({ provider: "google", options })
        : await auth.signInWithOAuth({ provider: "google", options });
    // On success the browser is already navigating to Google; only a failure comes back here.
    if (error) {
      setFailed(true);
      setPending(false);
    }
  };

  return (
    <div className="flex flex-col items-start gap-2">
      <Button
        onClick={start}
        disabled={pending || !mode}
        data-testid="google-sign-in"
        data-mode={mode ?? undefined}
      >
        Continue with Google
      </Button>
      {failed && (
        <p role="alert" className="text-alert text-sm">
          {draft("Could not reach Google sign-in. Please try again.")}
        </p>
      )}
    </div>
  );
}
