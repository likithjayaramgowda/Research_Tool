"use client";

import { createContext, use, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { useLibrary } from "@/components/library/library-provider";
import { useConversation } from "@/components/litlens/conversation-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { accessToken } from "@/lib/auth/token";
import { draft } from "@/lib/copy";
import { type CardBundle, demoTopicHasCards, loadCards, none } from "@/lib/cards/read";
import { makeCard } from "@/lib/cards/make";
import {
  STOP_THE_RUN,
  WAIT_AND_RETRY,
  cardRefusal,
  noFieldFilled,
  removedFromCard,
} from "@/lib/cards/messages";
import type { CardData } from "@/lib/cards/types";
import { cardFromReply } from "@/lib/cards/wire";
import { DEMO_COLLECTION_ID, listDemoPapers } from "@/lib/demo/library";
import { AskError } from "@/lib/questions/ask";
import { toPaper, toPassage } from "@/lib/questions/wire";
import { browserClient } from "@/lib/supabase/client";
import type { Paper } from "@/lib/types";

/** How long to wait before trying the same paper again after "busy", in milliseconds. */
export const RETRY_WAIT_MS = { provider_busy: 20_000, question_in_flight: 4_000 } as const;
/** How many times one paper is tried again after a wait, before it is given up on. */
export const MAX_TRIES = 4;

export interface CardRun {
  /** Papers in this run, and how many are done (made, failed or skipped). */
  total: number;
  done: number;
  /** The Stop button was pressed: the card in flight finishes, then the run ends. */
  stopping: boolean;
}

interface Cards {
  /** The cards of the current topic's papers; null until the first read answers. */
  papers: Paper[] | null;
  cards: ReadonlyMap<string, CardData>;
  loadFailed: boolean;
  /** Whether this desk can make cards: a signed-in student's own library, never the demo. */
  canMake: boolean;
  /** The paper being written now, if any. */
  making: string | null;
  run: CardRun | null;
  /** A sentence about the last paper that failed, by paper id. */
  problems: ReadonlyMap<string, string>;
  /** Said after a run that stopped early, or a card that came out empty. */
  notice: string | null;
  make: (paperId: string) => void;
  makeMissing: () => void;
  stop: () => void;
}

const CardsContext = createContext<Cards | null>(null);

/** The cards of this desk, or null outside one (for example the sample desk). */
export function useCards(): Cards | null {
  return use(CardsContext);
}

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(timer), resolve()), { once: true });
  });

/**
 * Holds the cards above the places that show them, so a run of "Make the missing cards" goes on
 * while the student reads an answer on another tab. Cards are made one at a time (one question or
 * card in flight per student, D39), on request only (D43).
 */
export function CardsProvider({
  workspace,
  children,
}: {
  workspace: "library" | "demo";
  children: React.ReactNode;
}) {
  const library = useLibrary();
  const topics = useTopics();
  const session = useSession();
  const conversation = useConversation();
  const { addEvidence } = conversation;
  const cardCharged = session?.cardCharged;
  const topicId = topics?.current?.id ?? (workspace === "demo" ? DEMO_COLLECTION_ID : undefined);

  const [bundle, setBundle] = useState<CardBundle>(none);
  const [papers, setPapers] = useState<Paper[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [making, setMaking] = useState<string | null>(null);
  const [run, setRun] = useState<CardRun | null>(null);
  const [problems, setProblems] = useState<ReadonlyMap<string, string>>(new Map());
  const [notice, setNotice] = useState<string | null>(null);

  // A topic switch starts afresh: nothing of the old topic's cards stays on the screen. The state
  // is cleared here and not by giving this provider a key, because a key would also remount
  // everything under it, and close the library dialog the student was using to switch topics.
  const [shownTopic, setShownTopic] = useState(topicId);
  if (shownTopic !== topicId) {
    setShownTopic(topicId);
    setBundle(none());
    setPapers(null);
    setLoadFailed(false);
    setProblems(new Map());
    setNotice(null);
  }
  const stopping = useRef(false);
  const busy = useRef(false);
  const aborter = useRef(new AbortController());

  // The papers whose cards are wanted: the library's ready papers, or the demo topic's.
  const [demoPapers, setDemoPapers] = useState<{ topic: string; papers: Paper[] } | null>(null);
  useEffect(() => {
    if (workspace !== "demo" || !topicId) return;
    let live = true;
    // A topic with no published cards has no tab, so its papers are not read a second time.
    const client = browserClient();
    demoTopicHasCards(client, topicId)
      .then((has) => (has ? listDemoPapers(client, topicId) : []))
      .then(
        (found) => live && setDemoPapers({ topic: topicId, papers: found }),
        () => live && setLoadFailed(true),
      );
    return () => {
      live = false;
    };
  }, [workspace, topicId]);

  const libraryPapers = library?.papers;
  const ready = useMemo<Paper[] | null>(() => {
    if (workspace === "demo")
      return demoPapers && demoPapers.topic === topicId ? demoPapers.papers : null;
    if (!libraryPapers) return null;
    return libraryPapers
      .filter((p) => p.status === "ready" && (!topicId || p.topicId === topicId))
      .map((p) => ({
        id: p.id,
        title: p.title ?? p.fileName,
        authors: [],
        pageCount: 0,
        status: "ready" as const,
      }));
  }, [workspace, demoPapers, libraryPapers, topicId]);
  const readyKey = ready?.map((p) => p.id).join(",") ?? null;

  const read = useCallback(async () => {
    if (!ready) return;
    try {
      const found = await loadCards(
        browserClient(),
        ready.map((p) => p.id),
      );
      setBundle(found);
      // Metadata from the database (year, authors) replaces the bare title the library lists.
      const byId = new Map(found.papers.map((p) => [p.id, p]));
      setPapers(ready.map((p) => byId.get(p.id) ?? p));
      addEvidence(found.passages, found.papers);
      setLoadFailed(false);
    } catch {
      setLoadFailed(true);
    }
    // `ready` is keyed by its ids: a library read that changed nothing must not read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [readyKey, addEvidence]);

  useEffect(() => {
    void Promise.resolve().then(read);
  }, [read]);

  useEffect(() => {
    const controller = aborter.current;
    return () => controller.abort();
  }, []);

  // A run for the topic being left finishes its card in flight and makes no more.
  useEffect(
    () => () => {
      stopping.current = true;
    },
    [topicId],
  );

  const cards = useMemo(() => new Map(bundle.cards.map((c) => [c.paperId, c])), [bundle.cards]);

  /** One paper: tries again after a wait while the service is busy. "stop" ends a whole run. */
  const one = useCallback(
    async (paperId: string): Promise<{ result: "ok" | "failed" | "stop"; why?: string }> => {
      for (let attempt = 1; attempt <= MAX_TRIES; attempt++) {
        try {
          const token = await accessToken();
          if (!token) throw new AskError("not_signed_in");
          const reply = await makeCard(token, paperId);
          cardCharged?.(reply.remaining);
          if (reply.status === "made") {
            const card = cardFromReply(reply);
            const evidencePapers = reply.papers.map(toPaper);
            addEvidence(reply.sources.map(toPassage), evidencePapers);
            setBundle((now) => ({
              ...now,
              cards: [...now.cards.filter((c) => c.paperId !== paperId), card],
            }));
            setProblems((now) => new Map([...now].filter(([id]) => id !== paperId)));
            if (reply.removed > 0) setNotice(removedFromCard(reply.removed));
          } else {
            setNotice(noFieldFilled());
          }
          return { result: "ok" };
        } catch (error) {
          const code = error instanceof AskError ? error.code : "network";
          if (WAIT_AND_RETRY.has(code) && attempt < MAX_TRIES && !stopping.current) {
            await wait(RETRY_WAIT_MS[code as keyof typeof RETRY_WAIT_MS], aborter.current.signal);
            if (aborter.current.signal.aborted) return { result: "stop" };
            continue;
          }
          const why = cardRefusal(code);
          setProblems((now) => new Map(now).set(paperId, why));
          return { result: STOP_THE_RUN.has(code) ? "stop" : "failed", why };
        }
      }
      return { result: "failed" };
    },
    [addEvidence, cardCharged],
  );

  const make = useCallback(
    (paperId: string) => {
      if (busy.current) return;
      busy.current = true;
      setNotice(null);
      setMaking(paperId);
      void one(paperId).finally(() => {
        busy.current = false;
        setMaking(null);
      });
    },
    [one],
  );

  const makeMissing = useCallback(() => {
    if (busy.current || !ready) return;
    const todo = ready.filter((p) => !cards.has(p.id)).map((p) => p.id);
    if (todo.length === 0) return;
    busy.current = true;
    stopping.current = false;
    setNotice(null);
    setRun({ total: todo.length, done: 0, stopping: false });
    void (async () => {
      let made = 0;
      let why: string | undefined;
      for (const paperId of todo) {
        if (stopping.current || aborter.current.signal.aborted) break;
        setMaking(paperId);
        const done = await one(paperId);
        setMaking(null);
        if (done.result === "ok") made += 1;
        setRun((now) => (now ? { ...now, done: now.done + 1 } : now));
        if (done.result === "stop") {
          why = done.why;
          break;
        }
      }
      busy.current = false;
      stopping.current = false;
      setRun(null);
      setNotice((now) =>
        made < todo.length ? [stoppedNote(made, todo.length), why].filter(Boolean).join(" ") : now,
      );
    })();
  }, [ready, cards, one]);

  const stop = useCallback(() => {
    stopping.current = true;
    setRun((now) => (now ? { ...now, stopping: true } : now));
  }, []);

  const value = useMemo<Cards>(
    () => ({
      papers,
      cards,
      loadFailed,
      canMake: workspace === "library",
      making,
      run,
      problems,
      notice,
      make,
      makeMissing,
      stop,
    }),
    [papers, cards, loadFailed, workspace, making, run, problems, notice, make, makeMissing, stop],
  );
  return <CardsContext value={value}>{children}</CardsContext>;
}

function stoppedNote(made: number, total: number): string {
  return draft(`${made} of ${total} cards made. The cards already made stay.`);
}
