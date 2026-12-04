import type { Metadata } from "next";
import { Suspense } from "react";

import { WorkspaceGate, WorkspaceLoading } from "@/components/auth/workspace-gate";
import { AppShell } from "@/components/litlens/app-shell";
import { draft } from "@/lib/copy";

export const metadata: Metadata = {
  title: "Your workspace, LitLens",
  description: draft("Your papers on a reading desk. Answers are still sample data."),
};

export default function Page() {
  return (
    <Suspense fallback={<WorkspaceLoading />}>
      <WorkspaceGate access="user" path="/app">
        <AppShell workspace="library" />
      </WorkspaceGate>
    </Suspense>
  );
}
