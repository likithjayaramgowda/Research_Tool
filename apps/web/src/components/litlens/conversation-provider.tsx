"use client";

import { createContext, use, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { accessToken } from "@/lib/auth/token";
import { AskError, type Scope, askQuestion } from "@/lib/questions/ask";
import type { MentionPaper } from "@/lib/questions/mentions";
import { type WireAnswer, toAnswerData, toPaper, toPassage } from "@/lib/questions/wire";
import { papers as samplePapers, passages as samplePassages } from "@/lib/fixtures";
import type { AnswerData, Paper, Passage } from "@/lib/types";

/** Where a question is on its way to an answer. */
export type Phase = "searching" | "writing" | "done" | "failed";

export interface Turn {
  id: string;
  /** The topic it was asked in (D40); absent where there are no topics. */
  topicId?: string;
  question: string;
  phase: Phase;
  /** The model's words as they arrive: unchecked, shown without citations. */
  draft: string;
  /** How the question ended, once it has. */
  answer?: WireAnswer;
  data?: AnswerData;
  /** An API refusal or failure code (messages.ts words it). */
  errorCode?: string;
}

interface Conversation {
  scope: Scope;
  /** The invented desk at /design/desk, which shows a hand-written answer. */
  sample: boolean;
  /**
   * This topic's questions, newest last. Held in this page only: anonymous answers are never
   * stored (D23).
   */
  turns: Turn[];
  busy: boolean;
  /** `papers`: those named with @, which the search is narrowed to (D37). */
  ask: (question: string, papers?: MentionPaper[]) => void;
  /** Every passage cited by an answer so far, and the papers they belong to. */
  passages: Passage[];
  papers: Paper[];
}

const ConversationContext = createContext<Conversation | null>(null);

export function useConversation(): Conversation {
  const value = use(ConversationContext);
  if (!value) throw new Error("useConversation must be used inside <ConversationProvider>");
  return value;
}

/**
 * Holds the questions asked on this page and what came back. The checked answer replaces the
 * streamed draft the moment it arrives; only then do citation chips and sources exist.
 */
export function ConversationProvider({
  scope,
  sample = false,
  children,
}: {
  scope: Scope;
  sample?: boolean;
  children: React.ReactNode;
}) {
  const session = useSession();
  const [turns, setTurns] = useState<Turn[]>([]);
  const counter = useRef(0);
  const controllers = useRef(new Set<AbortController>());
  const charged = session?.questionCharged;
  const topicId = useTopics()?.current?.id;

  useEffect(() => {
    const open = controllers.current;
    return () => open.forEach((controller) => controller.abort());
  }, []);

  const change = useCallback((id: string, edit: (turn: Turn) => Turn) => {
    setTurns((all) => all.map((turn) => (turn.id === id ? edit(turn) : turn)));
  }, []);

  const ask = useCallback(
    (question: string, mentioned: MentionPaper[] = []) => {
      const id = `q${++counter.current}`;
      const controller = new AbortController();
      controllers.current.add(controller);
      setTurns((all) => [...all, { id, topicId, question, phase: "searching", draft: "" }]);
      void (async () => {
        try {
          const token = await accessToken();
          if (!token) throw new AskError("not_signed_in");
          await askQuestion(
            token,
            question,
            scope,
            {
              onStart: (remaining) => {
                if (remaining !== null) charged?.(remaining);
              },
              onDraft: (text) =>
                change(id, (turn) => ({ ...turn, phase: "writing", draft: turn.draft + text })),
              onFinal: (answer) =>
                change(id, (turn) => ({
                  ...turn,
                  phase: "done",
                  answer,
                  data: toAnswerData(id, answer),
                })),
            },
            controller.signal,
            mentioned.map((paper) => paper.id),
            undefined,
            topicId,
          );
        } catch (error) {
          if (controller.signal.aborted) return;
          const code = error instanceof AskError ? error.code : "network";
          change(id, (turn) => ({ ...turn, phase: "failed", errorCode: code }));
        } finally {
          controllers.current.delete(controller);
        }
      })();
    },
    [scope, topicId, change, charged],
  );

  const { passages, papers } = useMemo(() => {
    // The sample desk shows a hand-written answer, so the passages it cites must be readable too.
    const passageById = new Map<string, Passage>(
      sample ? samplePassages.map((p) => [p.id, p]) : [],
    );
    const paperById = new Map<string, Paper>(sample ? samplePapers.map((p) => [p.id, p]) : []);
    for (const turn of turns) {
      for (const source of turn.answer?.sources ?? [])
        passageById.set(source.chunk_id, toPassage(source));
      for (const paper of turn.answer?.papers ?? []) paperById.set(paper.id, toPaper(paper));
    }
    return { passages: [...passageById.values()], papers: [...paperById.values()] };
  }, [turns, sample]);

  const busy = turns.some((turn) => turn.phase === "searching" || turn.phase === "writing");
  const here = useMemo(
    () => turns.filter((turn) => !turn.topicId || turn.topicId === topicId),
    [turns, topicId],
  );
  const value = useMemo(
    () => ({ scope, sample, turns: here, busy, ask, passages, papers }),
    [scope, sample, here, busy, ask, passages, papers],
  );
  return <ConversationContext value={value}>{children}</ConversationContext>;
}
