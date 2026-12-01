"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { buttonVariants } from "@/components/ui/button";
import { LIBRARY_PATH, type SessionKind, demoTargetFor, safeNextPath } from "@/lib/auth/paths";
import { signInErrorMessage } from "@/lib/auth/sign-in-error";
import { browserClient } from "@/lib/supabase/client";
import { DemoEntry } from "./demo-entry";
import { GoogleSignIn } from "./google-sign-in";
import { draft } from "@/lib/copy";

interface SignInOptionsProps {
  /** Turnstile's public site key, read on the server at request time. */
  turnstileSiteKey: string | null;
}

/**
 * The sign-in choices: Google for your own library, or the demo without an account.
 *
 * Reads `?next=` (where to go afterwards) and `?error=` from the URL, so it renders behind a
 * Suspense boundary while the rest of the page stays static. A Google user never sees this page
 * (the proxy sends them to their library), but an anonymous demo visitor does: this is where
 * they upgrade.
 */
export function SignInOptions({ turnstileSiteKey }: SignInOptionsProps) {
  const params = useSearchParams();
  const next = safeNextPath(params.get("next"), LIBRARY_PATH);
  const errorCode = params.get("error");
  const error = signInErrorMessage(errorCode);
  const current = useCurrentSessionKind();
  // A demo visitor links Google to their session, unless that Google account already has a
  // library (linking was just refused): then they sign in to it and the demo session ends.
  // Null until we know, so a quick click cannot start a new account instead of an upgrade.
  const googleMode =
    current === "loading"
      ? null
      : current === "anonymous" && errorCode !== "identity_already_exists"
        ? "link"
        : "sign-in";

  return (
    <div className="flex flex-col gap-10">
      {error && (
        <p role="alert" className="text-alert text-sm">
          {error}
        </p>
      )}
      <section aria-labelledby="google-heading" className="flex flex-col gap-3">
        <h2 id="google-heading" className="text-lg">
          Your library
        </h2>
        <p className="text-graphite text-sm">
          {draft(
            "Sign in with Google to upload your own papers to a private library. LitLens only sees your name and email address.",
          )}
        </p>
        <GoogleSignIn next={next} mode={googleMode} />
      </section>

      <section aria-labelledby="demo-heading" className="flex flex-col gap-3">
        <h2 id="demo-heading" className="text-lg">
          The demo
        </h2>
        <p className="text-graphite text-sm">
          {draft(
            "No account needed. Read a library of open-access papers on retrieval and evaluation, and ask a few questions of your own.",
          )}
        </p>
        {current === "anonymous" ? (
          <Link href={demoTargetFor(next)} className={buttonVariants({ variant: "outline" })}>
            Back to the demo
          </Link>
        ) : (
          <DemoEntry siteKey={turnstileSiteKey} target={demoTargetFor(next)} />
        )}
      </section>
    </div>
  );
}

/**
 * Whether this browser already holds a session, read from the cookie for display only. Nothing
 * here grants access: the server checks the token on every request.
 */
function useCurrentSessionKind(): SessionKind | "loading" {
  const [kind, setKind] = useState<SessionKind | "loading">("loading");
  useEffect(() => {
    let live = true;
    void browserClient()
      .auth.getSession()
      .then(({ data }) => {
        if (!live) return;
        const user = data.session?.user;
        setKind(!user ? "none" : user.is_anonymous ? "anonymous" : "user");
      });
    return () => {
      live = false;
    };
  }, []);
  return kind;
}
