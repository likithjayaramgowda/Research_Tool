"use client";

import { createContext, use, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useLibrary } from "@/components/library/library-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { accessToken } from "@/lib/auth/token";
import { findStatedGaps, loadGaps, loadIdeas, makeIdeas } from "@/lib/gaps/read";
import { NO_IDEAS_MADE, gapsRefusal } from "@/lib/gaps/messages";
import { type IdeaSet, type PaperGaps, MIN_PAPERS_FOR_IDEAS, withGaps } from "@/lib/gaps/types";
import { AskError } from "@/lib/questions/ask";
import { browserClient } from "@/lib/supabase/client";

export interface GapPaper {
  id: string;
  title: string;
}

interface Gaps {
  papers: readonly GapPaper[];
  readyIds: readonly string[];
  /** Stated gaps already found, by paper id. Absent means not looked for yet. */
  stated: ReadonlyMap<string, PaperGaps>;
  ideas: IdeaSet | null;
  /** "ideas", a paper id, or null when nothing is being written. */
  working: string | null;
  notice: string | null;
  canMakeIdeas: boolean;
  findFor: (paperId: string) => void;
  makeIdeas: () => void;
}

const GapsContext = createContext<Gaps | null>(null);

/** The topic's research gaps, or null outside a signed-in student's own library. */
export function useGaps(): Gaps | null {
  return use(GapsContext);
}

/**
 * The gaps the authors state, per paper, and the ideas made from them, per topic. Everything is
 * made only when asked for, one call at a time (one question, card or check in flight, D39).
 */
export function GapsProvider({ children }: { children: React.ReactNode }) {
  const library = useLibrary();
  const topics = useTopics();
  const topicId = topics?.current?.id;
  const [stated, setStated] = useState<ReadonlyMap<string, PaperGaps>>(new Map());
  const [ideas, setIdeas] = useState<IdeaSet | null>(null);
  const [working, setWorking] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const busy = useRef(false);

  const [shownTopic, setShownTopic] = useState(topicId);
  if (shownTopic !== topicId) {
    setShownTopic(topicId);
    setStated(new Map());
    setIdeas(null);
    setNotice(null);
  }

  const libraryPapers = library?.papers;
  const papers = useMemo<GapPaper[]>(
    () =>
      (libraryPapers ?? [])
        .filter((p) => p.status === "ready" && (!topicId || p.topicId === topicId))
        .map((p) => ({ id: p.id, title: p.title ?? p.fileName })),
    [libraryPapers, topicId],
  );
  const readyIds = useMemo(() => papers.map((p) => p.id), [papers]);
  const readyKey = readyIds.join(",");

  useEffect(() => {
    if (!topicId || readyIds.length === 0) return;
    let live = true;
    const client = browserClient();
    loadGaps(client, readyIds).then(
      (found) => live && setStated(new Map(found.map((g) => [g.paperId, g]))),
      () => undefined,
    );
    loadIdeas(client, topicId).then(
      (set) => live && setIdeas(set),
      () => undefined,
    );
    return () => {
      live = false;
    };
    // Keyed by the ids: a library read that changed nothing must not read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topicId, readyKey]);

  const fail = useCallback((error: unknown) => {
    setNotice(gapsRefusal(error instanceof AskError ? error.code : "provider_unavailable"));
  }, []);

  const findFor = useCallback(
    (paperId: string) => {
      if (busy.current) return;
      busy.current = true;
      setWorking(paperId);
      setNotice(null);
      void (async () => {
        try {
          const token = await accessToken();
          if (!token) throw new AskError("not_signed_in");
          const reply = await findStatedGaps(token, paperId);
          setStated((old) => new Map(old).set(paperId, reply.gaps));
        } catch (error) {
          fail(error);
        } finally {
          busy.current = false;
          setWorking(null);
        }
      })();
    },
    [fail],
  );

  const makeTopicIdeas = useCallback(() => {
    if (busy.current || !topicId) return;
    busy.current = true;
    setWorking("ideas");
    setNotice(null);
    void (async () => {
      try {
        const token = await accessToken();
        if (!token) throw new AskError("not_signed_in");
        const reply = await makeIdeas(token, topicId);
        if (reply.set) setIdeas(reply.set);
        else setNotice(reply.message ?? NO_IDEAS_MADE);
      } catch (error) {
        fail(error);
      } finally {
        busy.current = false;
        setWorking(null);
      }
    })();
  }, [topicId, fail]);

  const value = useMemo<Gaps>(
    () => ({
      papers,
      readyIds,
      stated,
      ideas,
      working,
      notice,
      canMakeIdeas: withGaps(stated) >= MIN_PAPERS_FOR_IDEAS,
      findFor,
      makeIdeas: makeTopicIdeas,
    }),
    [papers, readyIds, stated, ideas, working, notice, findFor, makeTopicIdeas],
  );
  return <GapsContext value={value}>{children}</GapsContext>;
}
