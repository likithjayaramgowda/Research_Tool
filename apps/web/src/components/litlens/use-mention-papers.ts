"use client";

import { useEffect, useMemo, useState } from "react";

import { useLibrary } from "@/components/library/library-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { DEMO_COLLECTION_ID, listDemoPapers } from "@/lib/demo/library";
import type { MentionPaper } from "@/lib/questions/mentions";
import { browserClient } from "@/lib/supabase/client";

/**
 * The papers "@" can name: the ready ones of the topic being asked. Null while they are not
 * known yet.
 *
 * A student's own come from the library already on the page, so a paper appears here the moment it
 * is ready. A demo topic's are read only when `wanted` first turns true, so a visitor who never
 * types "@" costs no extra request.
 */
export function useMentionPapers(
  scope: "library" | "demo",
  wanted: boolean,
): { papers: MentionPaper[] | null; failed: boolean } {
  const own = useLibrary()?.papers;
  const topicId = useTopics()?.current?.id ?? DEMO_COLLECTION_ID;
  const [found, setFound] = useState<{ topicId: string; papers: MentionPaper[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const demo = found?.topicId === topicId ? found.papers : null;
  const read = scope === "demo" && wanted && demo === null;

  useEffect(() => {
    if (!read) return;
    let current = true;
    listDemoPapers(browserClient(), topicId).then(
      (papers) => {
        if (!current) return;
        setFailed(false);
        setFound({ topicId, papers: papers.map((p) => ({ id: p.id, title: p.title })) });
      },
      () => current && setFailed(true),
    );
    return () => {
      current = false;
    };
  }, [read, topicId]);

  const ready = useMemo(
    () =>
      own
        ?.filter((p) => p.status === "ready")
        .map((p) => ({ id: p.id, title: p.title ?? p.fileName })) ?? null,
    [own],
  );
  return scope === "demo" ? { papers: demo, failed } : { papers: ready, failed: false };
}
