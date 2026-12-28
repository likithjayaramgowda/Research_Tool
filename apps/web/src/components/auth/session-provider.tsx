"use client";

import { createContext, use, useCallback, useEffect, useState } from "react";

import {
  type Allowance,
  afterCard,
  afterQuestion,
  recordActivityOnce,
  rememberAllowance,
} from "@/lib/auth/activity";
import type { Viewer } from "@/lib/auth/viewer";
import { browserClient } from "@/lib/supabase/client";

interface SessionValue {
  viewer: Viewer;
  /** Null until the activity ping answers, or if it could not. */
  allowance: Allowance | null;
  /** A question was charged: `remaining` is what the API says is left today. */
  questionCharged: (remaining: number) => void;
  /** A paper card was charged: `remaining` is what the API says is left today. */
  cardCharged: (remaining: number) => void;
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

  // Stable, so a component can depend on it without restarting when the allowance changes.
  const questionCharged = useCallback(
    (remaining: number) => {
      setAllowance((current) => {
        if (!current) return current;
        const next = afterQuestion(current, remaining);
        rememberAllowance(viewer.sessionId, next, sessionStore());
        return next;
      });
    },
    [viewer.sessionId],
  );

  const cardCharged = useCallback(
    (remaining: number) => {
      setAllowance((current) => {
        if (!current) return current;
        const next = afterCard(current, remaining);
        rememberAllowance(viewer.sessionId, next, sessionStore());
        return next;
      });
    },
    [viewer.sessionId],
  );

  return (
    <SessionContext value={{ viewer, allowance, questionCharged, cardCharged }}>
      {children}
    </SessionContext>
  );
}

/** The session, or null outside a workspace (for example the /design page's samples). */
export function useSession(): SessionValue | null {
  return use(SessionContext);
}
