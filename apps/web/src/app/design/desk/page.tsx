import type { Metadata } from "next";
import { Suspense } from "react";

import { WorkspaceGate, WorkspaceLoading } from "@/components/auth/workspace-gate";
import { AppShell } from "@/components/litlens/app-shell";

export const metadata: Metadata = {
  title: "Sample desk, LitLens",
  robots: { index: false },
};

/**
 * The reading desk filled with invented papers and a hand-written answer. Unlinked, like the rest
 * of /design: it is the fixed data the lens, chip and citation-style tests need, now that /demo
 * shows real papers.
 */
export default function Page() {
  return (
    <Suspense fallback={<WorkspaceLoading />}>
      <WorkspaceGate access="session" path="/design/desk">
        <AppShell workspace="sample" />
      </WorkspaceGate>
    </Suspense>
  );
}
