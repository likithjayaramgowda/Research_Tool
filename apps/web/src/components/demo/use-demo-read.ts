"use client";

import type { SupabaseClient } from "@supabase/supabase-js";
import { useEffect, useState } from "react";

import { browserClient } from "@/lib/supabase/client";

/** One read of the demo, made with the visitor's session when the component appears. */
export function useDemoRead<T>(read: (client: SupabaseClient) => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let current = true;
    read(browserClient()).then(
      (found) => current && setData(found),
      () => current && setFailed(true),
    );
    return () => {
      current = false;
    };
  }, [read]);
  return { data, failed };
}
