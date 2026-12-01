"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { browserClient } from "@/lib/supabase/client";
import { Turnstile } from "./turnstile";
import { draft } from "@/lib/copy";

interface DemoEntryProps {
  /** Cloudflare Turnstile's public site key, or null when it is not configured. */
  siteKey: string | null;
  /** Where to go once the session exists (always a page a demo session may see). */
  target: string;
}

/**
 * "Try the demo" without an account: an anonymous Supabase session behind Turnstile (D8).
 *
 * The button stays disabled until Turnstile has produced a token, and Supabase Auth refuses an
 * anonymous sign-in without a valid one, so skipping this component does not get a session
 * either. An anonymous session has no profile row (D21) and writes nothing to the database
 * (D23); it can read the demo library and ask a few live questions.
 */
export function DemoEntry({ siteKey, target }: DemoEntryProps) {
  const [token, setToken] = useState<string | null>(null);
  const [checkFailed, setCheckFailed] = useState(false);
  const [signInFailed, setSignInFailed] = useState(false);
  const [pending, setPending] = useState(false);
  const [resetSignal, setResetSignal] = useState(0);

  if (!siteKey) {
    return (
      <p role="alert" className="text-alert text-sm">
        {draft("The demo is not available right now. Please try again later.")}
      </p>
    );
  }

  const enter = async () => {
    if (!token) return;
    setPending(true);
    setSignInFailed(false);
    const { error } = await browserClient().auth.signInAnonymously({
      options: { captchaToken: token },
    });
    if (error) {
      // A token works once, so a retry needs a fresh check.
      setSignInFailed(true);
      setPending(false);
      setResetSignal((n) => n + 1);
      return;
    }
    // A full page load, so the server renders the demo with the new session cookies.
    window.location.assign(target);
  };

  return (
    <div className="flex flex-col items-start gap-3">
      <Turnstile
        siteKey={siteKey}
        resetSignal={resetSignal}
        onToken={(next) => {
          setToken(next);
          if (next) setCheckFailed(false);
        }}
        onError={() => setCheckFailed(true)}
      />
      <Button
        variant="outline"
        onClick={enter}
        disabled={!token || pending}
        data-testid="demo-sign-in"
      >
        Try the demo
      </Button>
      {(checkFailed || signInFailed) && (
        <p role="alert" className="text-alert text-sm" data-testid="demo-error">
          {checkFailed
            ? draft(
                "We could not check that you are a person, so the demo cannot open. Reload the page to try again.",
              )
            : draft("The demo did not open. Please try again.")}
        </p>
      )}
    </div>
  );
}
