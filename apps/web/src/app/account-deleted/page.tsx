import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { SiteFooter } from "@/components/site/site-footer";
import { SiteHeader } from "@/components/site/site-header";
import { buttonVariants } from "@/components/ui/button";
import { draft } from "@/lib/copy";

export const metadata: Metadata = { title: "Account deleted, LitLens", robots: { index: false } };

type Search = Promise<{ state?: string | string[] }>;

/** The signed-out end of "Delete my account". */
export default function AccountDeletedPage({ searchParams }: { searchParams: Search }) {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-16 sm:px-8">
        {/* The address says whether the deletion had finished, so it is read per request. */}
        <Suspense fallback={<div className="min-h-40" />}>
          <Outcome searchParams={searchParams} />
        </Suspense>
        <Link href="/" className={buttonVariants({ variant: "outline" })}>
          {draft("Back to the home page")}
        </Link>
      </main>
      <SiteFooter />
    </>
  );
}

async function Outcome({ searchParams }: { searchParams: Search }) {
  const queued = (await searchParams).state === "queued";
  return (
    <div className="mb-8 max-w-[60ch]">
      <h1 className="text-2xl">
        {queued
          ? draft("Your account is being deleted")
          : draft("Your account and all your data are deleted")}
      </h1>
      <p className="reading mt-4">
        {queued
          ? draft(
              "LitLens has your request and has signed you out. The deletion usually finishes within 30 minutes, and takes longer if the monthly processing allowance is spent.",
            )
          : draft("You are signed out. Thank you for trying LitLens.")}
      </p>
    </div>
  );
}
