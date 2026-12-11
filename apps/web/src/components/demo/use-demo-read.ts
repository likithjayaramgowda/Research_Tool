"use client";

import type { SupabaseClient } from "@supabase/supabase-js";
import { useCallback, useEffect, useState } from "react";

import { useTopics } from "@/components/topics/topics-provider";
import { DEMO_COLLECTION_ID } from "@/lib/demo/library";
import { browserClient } from "@/lib/supabase/client";

/**
 * One read of the current demo topic, made with the visitor's session when the component appears
 * and again when the topic changes. It waits until the topics are known, so a link straight to a
 * second topic does not read the first one too. If they cannot be read, it reads the first.
 */
export function useDemoRead<T>(read: (client: SupabaseClient, topicId: string) => Promise<T>) {
  const topics = useTopics();
  const topicId = topics?.current?.id ?? (!topics || topics.failed ? DEMO_COLLECTION_ID : null);
  const [result, setResult] = useState<{ topicId: string; data?: T } | null>(null);
  const load = useCallback(
    () => (topicId ? read(browserClient(), topicId) : null),
    [read, topicId],
  );
  useEffect(() => {
    let current = true;
    if (!topicId) return;
    load()?.then(
      (data) => current && setResult({ topicId, data }),
      () => current && setResult({ topicId }),
    );
    return () => {
      current = false;
    };
  }, [load, topicId]);
  // What was read for another topic is never shown under this one.
  const mine = result && result.topicId === topicId ? result : null;
  return { data: mine?.data ?? null, failed: mine !== null && mine.data === undefined };
}
