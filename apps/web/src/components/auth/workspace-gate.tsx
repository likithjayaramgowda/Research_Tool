import { redirect } from "next/navigation";

import { type Access, allows, signInPathFor } from "@/lib/auth/paths";
import { currentViewer } from "@/lib/auth/session";
import { sessionKind } from "@/lib/auth/viewer";
import { SessionProvider } from "./session-provider";

interface WorkspaceGateProps {
  /** "user" for the library, "session" for the demo (anonymous sessions allowed). */
  access: Exclude<Access, "public">;
  /** This page's path, to come back to after signing in. */
  path: string;
  children: React.ReactNode;
}

/**
 * Renders a workspace only for a visitor with the right session; sends anyone else to sign-in.
 *
 * The proxy has normally done this already, before the page started. Checking again here, on
 * the server, means a page can never render for the wrong visitor even if the proxy's matcher is
 * changed one day. Row-level security in the database remains the real boundary for data.
 *
 * It reads the session, so it must sit inside a <Suspense> boundary (Cache Components).
 */
export async function WorkspaceGate({ access, path, children }: WorkspaceGateProps) {
  const viewer = await currentViewer();
  if (!viewer || !allows(access, sessionKind(viewer))) redirect(signInPathFor(path));
  return <SessionProvider viewer={viewer}>{children}</SessionProvider>;
}

/** What shows for the moment before the session has been read. */
export function WorkspaceLoading() {
  return (
    <div className="flex h-dvh items-center justify-center">
      <p className="text-graphite text-sm" role="status">
        Opening the desk
      </p>
    </div>
  );
}
