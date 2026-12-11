"use client";

import { useId } from "react";

import { draft } from "@/lib/copy";
import { cn } from "@/lib/utils";
import { useTopics } from "./topics-provider";

/**
 * Switches topic. A native select, so it works with a keyboard, a screen reader and a phone's own
 * picker. The demo shows it only when there is more than one topic to switch between.
 */
export function TopicSelect({
  showLabel = false,
  className,
}: {
  showLabel?: boolean;
  className?: string;
}) {
  const context = useTopics();
  const id = useId();
  if (!context?.topics || !context.current) return null;
  if (context.kind === "demo" && context.topics.length < 2) return null;
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <label htmlFor={id} className={showLabel ? "text-sm font-semibold" : "sr-only"}>
        {draft("Topic")}
      </label>
      <select
        id={id}
        value={context.current.id}
        onChange={(event) => context.select(event.target.value)}
        className="border-input bg-sheet focus-visible:ring-ring h-9 w-full min-w-0 truncate rounded-md border px-2 text-sm font-semibold outline-none focus-visible:ring-2"
      >
        {context.topics.map((topic) => (
          <option key={topic.id} value={topic.id}>
            {topic.name}
          </option>
        ))}
      </select>
    </div>
  );
}
