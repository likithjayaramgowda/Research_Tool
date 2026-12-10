"use client";

import { useEffect, useMemo, useState } from "react";

import { useLibrary } from "@/components/library/library-provider";
import { listDemoPapers } from "@/lib/demo/library";
import type { MentionPaper } from "@/lib/questions/mentions";
import { browserClient } from "@/lib/supabase/client";

/**
 * The papers "@" can name: the ready ones of the library being asked. Null while they are not
 * known yet.
 *
 * A student's own come from the library already on the page, so a paper appears here the moment it
 * is ready. The demo's are read only when `wanted` first turns true, so a visitor who never types
 * "@" costs no extra request.
 */
export function useMentionPapers(
  scope: "library" | "demo",
  wanted: boolean,
): { papers: MentionPaper[] | null; failed: boolean } {
  const own = useLibrary()?.papers;
  const [demo, setDemo] = useState<MentionPaper[] | null>(null);
  const [failed, setFailed] = useState(false);
  const read = scope === "demo" && wanted && demo === null;

  useEffect(() => {
    if (!read) return;
    let current = true;
    listDemoPapers(browserClient()).then(
      (found) => {
        if (!current) return;
        setFailed(false);
        setDemo(found.map((p) => ({ id: p.id, title: p.title })));
      },
      () => current && setFailed(true),
    );
    return () => {
      current = false;
    };
  }, [read]);

  const ready = useMemo(
    () =>
      own
        ?.filter((p) => p.status === "ready")
        .map((p) => ({ id: p.id, title: p.title ?? p.fileName })) ?? null,
    [own],
  );
  return scope === "demo" ? { papers: demo, failed } : { papers: ready, failed: false };
}
