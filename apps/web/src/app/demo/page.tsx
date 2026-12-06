import type { Metadata } from "next";
import { Suspense } from "react";

import { WorkspaceGate, WorkspaceLoading } from "@/components/auth/workspace-gate";
import { AppShell } from "@/components/litlens/app-shell";

export const metadata: Metadata = {
  title: "Demo, LitLens",
  description:
    "A reading desk for your papers. Ask a question and see where each answer comes from.",
};

export default function Page() {
  return (
    <Suspense fallback={<WorkspaceLoading />}>
      <WorkspaceGate access="session" path="/demo">
        <AppShell workspace="demo" />
      </WorkspaceGate>
    </Suspense>
  );
}
