import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { SignInOptions } from "@/components/auth/sign-in-options";
import { DemoLoop } from "@/components/litlens/demo-loop";
import { SiteFooter } from "@/components/site/site-footer";
import { SiteHeader } from "@/components/site/site-header";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Sign in, LitLens" };

export default function SignInPage() {
  return (
    <>
      <SiteHeader />
      <main className="relative mx-auto w-full max-w-6xl flex-1 px-4 py-16 sm:px-8">
        <h1 className="text-2xl">Sign in</h1>
        <div className="mt-6 lg:max-w-md">
          {/* The options read the URL, so they stream in; this placeholder keeps their space. */}
          <Suspense fallback={<SignInFallback />}>
            <SignInOptionsWithKey />
          </Suspense>
        </div>
        {/* D19's quiet variant: slower, fainter, plays once. It must not compete with sign-in. */}
        <DemoLoop variant="quiet" className="mt-12 lg:absolute lg:top-16 lg:right-8 lg:mt-0" />
      </main>
      <SiteFooter />
    </>
  );
}

/**
 * Reads the Turnstile site key at request time rather than baking it into the build, so one
 * build can be started with Cloudflare's always-pass or always-fail test key (the e2e tests do
 * both) or with the real key. The key is public; it is the secret that Supabase Auth holds.
 */
async function SignInOptionsWithKey() {
  await connection();
  return <SignInOptions turnstileSiteKey={process.env.TURNSTILE_SITE_KEY || null} />;
}

function SignInFallback() {
  return (
    <div className="flex flex-col gap-3" aria-hidden>
      <p className="font-heading text-lg">Your library</p>
      <Button disabled>Continue with Google</Button>
    </div>
  );
}
