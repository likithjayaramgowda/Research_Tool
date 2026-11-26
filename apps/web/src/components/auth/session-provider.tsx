"use client";

import { createContext, use, useEffect, useState } from "react";

import { type Allowance, recordActivityOnce } from "@/lib/auth/activity";
import type { Viewer } from "@/lib/auth/viewer";
import { browserClient } from "@/lib/supabase/client";

interface SessionValue {
  viewer: Viewer;
  /** Null until the activity ping answers, or if it could not. */
  allowance: Allowance | null;
}

const SessionContext = createContext<SessionValue | null>(null);

function sessionStore() {
  try {
    return window.sessionStorage;
  } catch {
    return null; // blocked site data: recordActivityOnce copes
  }
}

/**
 * Hands the visitor's session to the workspace, and sends the activity ping (D25) once per
 * session when the workspace first loads. Works the same for anonymous demo sessions, which have
 * no profile row (D21): nothing here reads one.
 */
export function SessionProvider({
  viewer,
  children,
}: {
  viewer: Viewer;
  children: React.ReactNode;
}) {
  const [allowance, setAllowance] = useState<Allowance | null>(null);

  useEffect(() => {
    let live = true;
    void recordActivityOnce(
      viewer.sessionId,
      async () => {
        const { data, error } = await browserClient().rpc("record_usage", { kind: "activity" });
        if (error) throw error;
        return data;
      },
      sessionStore(),
    ).then((result) => {
      if (live) setAllowance(result);
    });
    return () => {
      live = false;
    };
  }, [viewer.sessionId]);

  return <SessionContext value={{ viewer, allowance }}>{children}</SessionContext>;
}

/** The session, or null outside a workspace (for example the /design page's samples). */
export function useSession(): SessionValue | null {
  return use(SessionContext);
}
