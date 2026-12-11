"use client";

import { createContext, use, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { browserClient } from "@/lib/supabase/client";
import { supabaseAnonKey } from "@/lib/supabase/env";
import { putFile, toUploadError, uploadApi } from "@/lib/uploads/api";
import { nextReadDelay, oneAtATime, watchPapers } from "@/lib/uploads/live";
import type { UploadErrorCode } from "@/lib/uploads/messages";
import { type LibraryPaper, listOwnPapers } from "@/lib/uploads/papers";
import { isBeingProcessed, isUnsettled } from "@/lib/uploads/processing";
import { checkUpload, declaredType } from "@/lib/uploads/validate";

/** A file this tab is sending, or failed to send. Finished ones leave the list. */
export interface Upload {
  key: string;
  name: string;
  paperId: string | null;
  /** The topic that was chosen when the file was added. */
  topicId?: string;
  /** Bytes sent, 0 to 100. */
  percent: number;
  state: "waiting" | "sending" | "failed";
  error?: UploadErrorCode;
}

interface Library {
  /** The current topic's papers. Null until the first read has answered. */
  papers: LibraryPaper[] | null;
  /** Every topic's: the limits are the student's, across all of them. */
  allPapers: LibraryPaper[] | null;
  loadFailed: boolean;
  uploads: Upload[];
  /** Papers this tab sent while the worker's host was refusing work. Not stored anywhere. */
  pausedIds: ReadonlySet<string>;
  reload: () => Promise<void>;
  add: (files: File[]) => void;
  dismiss: (key: string) => void;
  /** Throws an UploadError if the paper could not be deleted. */
  remove: (paperId: string) => Promise<void>;
  /** After a topic is deleted: remove its files and read the library again. */
  tidy: () => Promise<void>;
}

const LibraryContext = createContext<Library | null>(null);

/** The signed-in visitor's real library, or null where the page shows sample data. */
export function useLibrary(): Library | null {
  return use(LibraryContext);
}

async function accessToken(): Promise<string | null> {
  const { data } = await browserClient().auth.getSession();
  return data.session?.access_token ?? null;
}

/**
 * Holds the library above both places that show it (the side pane and the phone drawer), so
 * closing the drawer does not lose an upload in progress.
 */
export function LibraryProvider({ children }: { children: React.ReactNode }) {
  const userId = useSession()?.viewer.userId;
  const topics = useTopics();
  const topicId = topics?.current?.id;
  const [papers, setPapers] = useState<LibraryPaper[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [pausedIds, setPausedIds] = useState<ReadonlySet<string>>(new Set());
  const api = useMemo(() => uploadApi(accessToken), []);
  // Files go one at a time, so each is checked against a library that includes the one before.
  const queue = useRef<Promise<void>>(Promise.resolve());

  const read = useMemo(() => {
    // Reads can overlap (an upload's own, and an event's): only the newest may be shown.
    let latest = 0;
    return async () => {
      if (!userId) return null;
      const turn = ++latest;
      try {
        const found = await listOwnPapers(browserClient(), userId);
        if (turn !== latest) return found;
        setPapers(found);
        setLoadFailed(false);
        return found;
      } catch {
        if (turn === latest) setLoadFailed(true);
        return null;
      }
    };
  }, [userId]);

  // For events and timers, which come in bursts: one read at a time, and one more afterwards.
  const reload = useMemo(() => oneAtATime(read), [read]);

  useEffect(() => {
    // Remove what an interrupted delete or an abandoned upload left behind. Nothing depends on
    // it succeeding; if it removed a paper, read the library again so the row goes too.
    void api
      .cleanup()
      .then((removed) => (removed ? reload() : undefined))
      .catch(() => {});
    void Promise.resolve().then(reload);
  }, [api, reload]);

  // Live progress (slice 1.4).
  useEffect(() => {
    if (!userId) return;
    return watchPapers(browserClient(), userId, () => void reload());
  }, [userId, reload]);

  const unsettled = papers?.some((paper) => isUnsettled(paper.status)) ?? false;
  const worked = papers?.some((paper) => isBeingProcessed(paper.status)) ?? false;
  useEffect(() => {
    if (!unsettled) return;
    // Fast while a worker has a paper; slower, then none, for papers only waiting to start.
    const began = Date.now();
    let timer: number | undefined;
    const schedule = () => {
      const delay = nextReadDelay(Date.now() - began, worked);
      if (delay === null) return;
      timer = window.setTimeout(() => {
        void reload();
        schedule();
      }, delay);
    };
    schedule();
    return () => window.clearTimeout(timer);
  }, [unsettled, worked, reload]);

  const change = useCallback((key: string, values: Partial<Upload>) => {
    setUploads((list) => list.map((u) => (u.key === key ? { ...u, ...values } : u)));
  }, []);

  const send = useCallback(
    async (key: string, file: File, into: string | undefined) => {
      let paperId: string | null = null;
      let stored = false;
      try {
        const held = (await read()) ?? [];
        const problem = checkUpload(
          file,
          held.map((paper) => paper.size),
        );
        if (problem) return change(key, { state: "failed", error: problem });
        const intent = await api.intent({
          name: file.name,
          size: file.size,
          type: declaredType(file),
          topicId: into,
        });
        paperId = intent.paperId;
        change(key, { state: "sending", paperId });
        await putFile(intent.uploadUrl, file, supabaseAnonKey(), (percent) =>
          change(key, { percent }),
        );
        stored = true;
        const { paused } = await api.complete(paperId);
        if (paused) setPausedIds((ids) => new Set(ids).add(paperId as string));
        await read();
        setUploads((list) => list.filter((u) => u.key !== key));
      } catch (error) {
        // A paper whose file never arrived would only take up room: remove it.
        if (paperId && !stored) await api.remove(paperId).catch(() => {});
        change(key, { state: "failed", error: toUploadError(error).code, paperId: null });
        await read();
      }
    },
    [api, change, read],
  );

  const add = useCallback(
    (files: File[]) => {
      for (const file of files) {
        const key = crypto.randomUUID();
        setUploads((list) => [
          ...list,
          { key, name: file.name, paperId: null, topicId, percent: 0, state: "waiting" },
        ]);
        queue.current = queue.current.then(() => send(key, file, topicId));
      }
    },
    [send, topicId],
  );

  const dismiss = useCallback((key: string) => {
    setUploads((list) => list.filter((u) => u.key !== key));
  }, []);

  const remove = useCallback(
    async (paperId: string) => {
      try {
        await api.remove(paperId);
      } catch (error) {
        const failure = toUploadError(error);
        // Already gone (another tab, say) is what was asked for.
        if (failure.code !== "paper_not_found") throw failure;
      } finally {
        await read();
      }
    },
    [api, read],
  );

  const tidy = useCallback(async () => {
    await api.cleanup().catch(() => {}); // it also runs the next time the library opens
    await read();
  }, [api, read]);

  // While the topics are still being read there is no "current" one to show.
  const mine =
    topics && !topics.current && !topics.failed
      ? null
      : topicId
        ? (papers?.filter((p) => p.topicId === topicId) ?? null)
        : papers;
  const here = uploads.filter((u) => !u.topicId || u.topicId === topicId);

  // Leaving the page would stop a transfer part-way: ask first.
  const busy = uploads.some((u) => u.state !== "failed");
  useEffect(() => {
    if (!busy) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);

  return (
    <LibraryContext
      value={{
        papers: mine,
        allPapers: papers,
        loadFailed,
        uploads: here,
        pausedIds,
        reload,
        add,
        dismiss,
        remove,
        tidy,
      }}
    >
      {children}
    </LibraryContext>
  );
}
