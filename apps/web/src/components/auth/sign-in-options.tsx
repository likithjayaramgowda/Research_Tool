"use client";

import { useSearchParams } from "next/navigation";

import { LIBRARY_PATH, safeNextPath } from "@/lib/auth/paths";
import { signInErrorMessage } from "@/lib/auth/sign-in-error";
import { GoogleSignIn } from "./google-sign-in";

/**
 * The sign-in choices. Reads `?next=` (where to go afterwards) and `?error=` from the URL, so it
 * renders in the browser behind a Suspense boundary while the rest of the page stays static.
 */
export function SignInOptions() {
  const params = useSearchParams();
  const next = safeNextPath(params.get("next"), LIBRARY_PATH);
  const error = signInErrorMessage(params.get("error"));

  return (
    <div className="flex flex-col gap-8">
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
          TODO(copy): Sign in with Google to upload your own papers to a private library. LitLens
          only sees your name and email address.
        </p>
        <GoogleSignIn next={next} />
      </section>
    </div>
  );
}
