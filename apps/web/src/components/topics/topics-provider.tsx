"use client";

import { createContext, use, useCallback, useEffect, useMemo, useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { browserClient } from "@/lib/supabase/client";
import {
  chooseTopic,
  createTopic,
  DEFAULT_TOPIC_NAME,
  deleteTopic,
  listDemoTopics,
  listOwnTopics,
  renameTopic,
  type Topic,
} from "@/lib/topics";

interface Topics {
  /** "own": the student's, which they can change. "demo": the shared ones, which nobody can. */
  kind: "own" | "demo";
  /** Null until the first read has answered. */
  topics: Topic[] | null;
  current: Topic | null;
  failed: boolean;
  /** How many times the visitor has switched: panes use it to start afresh. */
  switches: number;
  select: (id: string) => void;
  /** These three throw a TopicError if the database refuses. */
  create: (name: string) => Promise<void>;
  rename: (id: string, name: string) => Promise<void>;
  remove: (id: string) => Promise<void>;
}

const TopicsContext = createContext<Topics | null>(null);

/** The topics of this desk, or null on the sample desk, which has none. */
export function useTopics(): Topics | null {
  return use(TopicsContext);
}

/** Where the student's last choice is kept in this browser. */
const REMEMBERED = "litlens.topic";

function wantedAtStart(kind: "own" | "demo"): string | null {
  try {
    return kind === "demo"
      ? new URLSearchParams(window.location.search).get("topic")
      : window.localStorage.getItem(REMEMBERED);
  } catch {
    return null; // storage can be switched off
  }
}

function remember(kind: "own" | "demo", topic: Topic, first: boolean): void {
  try {
    if (kind === "own") return window.localStorage.setItem(REMEMBERED, topic.id);
    // The demo's choice is in the address, so a link to a topic can be shared.
    const address = new URL(window.location.href);
    if (first || !topic.slug) address.searchParams.delete("topic");
    else address.searchParams.set("topic", topic.slug);
    window.history.replaceState(window.history.state, "", address);
  } catch {
    // Not being remembered is harmless.
  }
}

export function TopicsProvider({
  kind,
  children,
}: {
  kind: "own" | "demo";
  children: React.ReactNode;
}) {
  const userId = useSession()?.viewer.userId;
  const [topics, setTopics] = useState<Topic[] | null>(null);
  const [currentId, setCurrentId] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [switches, setSwitches] = useState(0);

  useEffect(() => {
    let live = true;
    const load = async () => {
      if (kind === "demo") return listDemoTopics(browserClient());
      if (!userId) return null;
      const found = await listOwnTopics(browserClient(), userId);
      // A student always has a topic to put papers in.
      return found.length > 0
        ? found
        : [await createTopic(browserClient(), userId, DEFAULT_TOPIC_NAME)];
    };
    load().then(
      (found) => {
        if (!live || !found) return;
        setTopics(found);
        setCurrentId(chooseTopic(found, wantedAtStart(kind))?.id ?? null);
      },
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [kind, userId]);

  const current = topics ? chooseTopic(topics, currentId) : null;

  const show = useCallback(
    (list: Topic[], id: string) => {
      const chosen = chooseTopic(list, id);
      setTopics(list);
      setCurrentId(chosen?.id ?? null);
      setSwitches((n) => n + 1);
      if (chosen) remember(kind, chosen, chosen.id === list[0]?.id);
    },
    [kind],
  );

  const select = useCallback(
    (id: string) => {
      if (topics) show(topics, id);
    },
    [topics, show],
  );

  const create = useCallback(
    async (name: string) => {
      if (!userId || !topics) return;
      const made = await createTopic(browserClient(), userId, name);
      show([...topics, made], made.id);
    },
    [userId, topics, show],
  );

  const rename = useCallback(async (id: string, name: string) => {
    await renameTopic(browserClient(), id, name);
    setTopics((list) => list?.map((t) => (t.id === id ? { ...t, name } : t)) ?? null);
  }, []);

  const remove = useCallback(
    async (id: string) => {
      if (!topics) return;
      await deleteTopic(browserClient(), id);
      const left = topics.filter((t) => t.id !== id);
      show(left, left[0]?.id ?? "");
    },
    [topics, show],
  );

  const value = useMemo(
    () => ({ kind, topics, current, failed, switches, select, create, rename, remove }),
    [kind, topics, current, failed, switches, select, create, rename, remove],
  );
  return <TopicsContext value={value}>{children}</TopicsContext>;
}
