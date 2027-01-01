"use client";

import { createContext, use, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useLibrary } from "@/components/library/library-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { accessToken } from "@/lib/auth/token";
import { STOP_THE_RUN, WAIT_AND_RETRY } from "@/lib/cards/messages";
import { AskError } from "@/lib/questions/ask";
import { loadTopicText, loadVerdicts, saveTopicText } from "@/lib/relevance/read";
import { relevanceRefusal, someNotChecked, stoppedNote } from "@/lib/relevance/messages";
import { PAPERS_PER_CALL, checkRelevance } from "@/lib/relevance/run";
import { type Verdict, isStale } from "@/lib/relevance/types";
import { browserClient } from "@/lib/supabase/client";

/** How long to wait before trying the same batch again after "busy", in milliseconds. */
export const RETRY_WAIT_MS = { provider_busy: 20_000, question_in_flight: 4_000 } as const;
export const MAX_TRIES = 4;

export interface RelevanceRun {
  total: number;
  done: number;
  stopping: boolean;
}

interface Relevance {
  /** What the student wrote they are researching; null until read. */
  topicText: string | null;
  saveTopic: (text: string) => Promise<boolean>;
  verdicts: ReadonlyMap<string, Verdict>;
  /** Papers whose verdict is missing or was made for a different topic text. */
  due: readonly string[];
  isStale: (paperId: string) => boolean;
  run: RelevanceRun | null;
  notice: string | null;
  checkDue: () => void;
  recheck: (paperId: string) => void;
  stop: () => void;
}

const RelevanceContext = createContext<Relevance | null>(null);

/** The topic's relevance, or null outside a signed-in student's own library. */
export function useRelevance(): Relevance | null {
  return use(RelevanceContext);
}

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(timer), resolve()), { once: true });
  });

/**
 * Holds the topic text and the verdicts of the current topic above the places that show them.
 * Papers are judged up to four at a time, on request only, one call at a time (one question, card
 * or check in flight per student, D39).
 */
export function RelevanceProvider({ children }: { children: React.ReactNode }) {
  const library = useLibrary();
  const topics = useTopics();
  const topicId = topics?.current?.id;

  const [topicText, setTopicText] = useState<string | null>(null);
  const [verdicts, setVerdicts] = useState<ReadonlyMap<string, Verdict>>(new Map());
  const [run, setRun] = useState<RelevanceRun | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const busy = useRef(false);
  const stopping = useRef(false);
  const aborter = useRef(new AbortController());

  const [shownTopic, setShownTopic] = useState(topicId);
  if (shownTopic !== topicId) {
    setShownTopic(topicId);
    setTopicText(null);
    setVerdicts(new Map());
    setNotice(null);
  }

  const libraryPapers = library?.papers;
  const readyIds = useMemo(
    () =>
      (libraryPapers ?? [])
        .filter((p) => p.status === "ready" && (!topicId || p.topicId === topicId))
        .map((p) => p.id),
    [libraryPapers, topicId],
  );
  const readyKey = readyIds.join(",");

  useEffect(() => {
    if (!topicId) return;
    let live = true;
    loadTopicText(browserClient(), topicId).then(
      (text) => live && setTopicText(text),
      () => live && setTopicText(""),
    );
    return () => {
      live = false;
    };
  }, [topicId]);

  useEffect(() => {
    if (readyIds.length === 0) return;
    let live = true;
    loadVerdicts(browserClient(), readyIds).then(
      (found) => live && setVerdicts(new Map(found.map((v) => [v.paperId, v]))),
      () => undefined,
    );
    return () => {
      live = false;
    };
    // Keyed by the ids: a library read that changed nothing must not read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [readyKey]);

  useEffect(() => {
    const controller = aborter.current;
    return () => controller.abort();
  }, []);
  useEffect(
    () => () => {
      stopping.current = true;
    },
    [topicId],
  );

  const text = topicText?.trim() ?? "";
  const stale = useCallback(
    (paperId: string) => {
      const v = verdicts.get(paperId);
      return v !== undefined && isStale(v, text);
    },
    [verdicts, text],
  );
  const due = useMemo(
    () => readyIds.filter((id) => !verdicts.has(id) || stale(id)),
    [readyIds, verdicts, stale],
  );

  const saveTopic = useCallback(
    async (next: string) => {
      if (!topicId) return false;
      try {
        await saveTopicText(browserClient(), topicId, next);
        setTopicText(next.trim());
        return true;
      } catch {
        return false;
      }
    },
    [topicId],
  );

  /** One batch, tried again after a wait while the service is busy. */
  const batch = useCallback(
    async (
      ids: string[],
    ): Promise<{ result: "ok" | "failed" | "stop"; why?: string; missed: number }> => {
      if (!topicId) return { result: "stop", missed: ids.length };
      for (let attempt = 1; attempt <= MAX_TRIES; attempt++) {
        try {
          const token = await accessToken();
          if (!token) throw new AskError("not_signed_in");
          const reply = await checkRelevance(token, topicId, ids);
          setVerdicts((now) => {
            const next = new Map(now);
            for (const c of reply.checked) next.set(c.paperId, { ...c });
            return next;
          });
          return { result: "ok", missed: reply.notChecked.length };
        } catch (error) {
          const code = error instanceof AskError ? error.code : "network";
          if (WAIT_AND_RETRY.has(code) && attempt < MAX_TRIES && !stopping.current) {
            await wait(RETRY_WAIT_MS[code as keyof typeof RETRY_WAIT_MS], aborter.current.signal);
            if (aborter.current.signal.aborted) return { result: "stop", missed: ids.length };
            continue;
          }
          const why = relevanceRefusal(code);
          return { result: STOP_THE_RUN.has(code) ? "stop" : "failed", why, missed: ids.length };
        }
      }
      return { result: "failed", missed: ids.length };
    },
    [topicId],
  );

  const runFor = useCallback(
    (ids: string[]) => {
      if (busy.current || ids.length === 0) return;
      busy.current = true;
      stopping.current = false;
      setNotice(null);
      setRun({ total: ids.length, done: 0, stopping: false });
      void (async () => {
        let done = 0;
        let missed = 0;
        let why: string | undefined;
        for (let from = 0; from < ids.length; from += PAPERS_PER_CALL) {
          if (stopping.current || aborter.current.signal.aborted) break;
          const part = ids.slice(from, from + PAPERS_PER_CALL);
          const result = await batch(part);
          missed += result.missed;
          if (result.result !== "ok") {
            why = result.why;
            if (result.result === "stop") break;
          } else {
            done += part.length;
          }
          setRun((now) =>
            now ? { ...now, done: Math.min(now.done + part.length, now.total) } : now,
          );
        }
        busy.current = false;
        stopping.current = false;
        setRun(null);
        setNotice(
          [
            done < ids.length ? stoppedNote(done - missed, ids.length) : null,
            missed > 0 ? someNotChecked(missed) : null,
            why ?? null,
          ]
            .filter(Boolean)
            .join(" ") || null,
        );
      })();
    },
    [batch],
  );

  const checkDue = useCallback(() => runFor([...due]), [runFor, due]);
  const recheck = useCallback((paperId: string) => runFor([paperId]), [runFor]);
  const stop = useCallback(() => {
    stopping.current = true;
    setRun((now) => (now ? { ...now, stopping: true } : now));
  }, []);

  const value = useMemo<Relevance>(
    () => ({
      topicText,
      saveTopic,
      verdicts,
      due,
      isStale: stale,
      run,
      notice,
      checkDue,
      recheck,
      stop,
    }),
    [topicText, saveTopic, verdicts, due, stale, run, notice, checkDue, recheck, stop],
  );
  return <RelevanceContext value={value}>{children}</RelevanceContext>;
}
