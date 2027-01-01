"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { draft } from "@/lib/copy";
import { TOPIC_TEXT_MAX } from "@/lib/relevance/read";
import { TOPIC_HELP } from "@/lib/relevance/messages";
import { useRelevance } from "./relevance-provider";

/**
 * "What are you researching?" at the top of the library, with one line of help. Saving it does not
 * check anything: checks run only when asked for, and a changed text marks the old verdicts as made
 * for an earlier topic.
 */
export function TopicBox() {
  const relevance = useRelevance();
  const [draftText, setDraftText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  if (!relevance || relevance.topicText === null) return null;
  const saved = relevance.topicText;
  const shown = draftText ?? saved;
  const changed = shown.trim() !== saved.trim();

  return (
    <form
      className="flex flex-col gap-2"
      data-testid="topic-box"
      onSubmit={(event) => {
        event.preventDefault();
        void relevance.saveTopic(shown).then((ok) => {
          setFailed(!ok);
          if (ok) setDraftText(null);
        });
      }}
    >
      <label htmlFor="research-topic" className="text-sm font-semibold">
        {draft("What are you researching?")}
      </label>
      <textarea
        id="research-topic"
        value={shown}
        maxLength={TOPIC_TEXT_MAX}
        rows={3}
        onChange={(event) => setDraftText(event.target.value)}
        aria-describedby="research-topic-help"
        className="border-input bg-background w-full rounded-md border px-3 py-2 text-sm"
      />
      <p id="research-topic-help" className="text-graphite text-xs">
        {TOPIC_HELP}
      </p>
      <div className="flex items-center gap-3">
        <Button type="submit" size="sm" variant="outline" disabled={!changed}>
          {draft("Save")}
        </Button>
        {failed && (
          <p role="alert" className="text-alert text-xs">
            {draft("The topic could not be saved. Try again.")}
          </p>
        )}
      </div>
    </form>
  );
}
