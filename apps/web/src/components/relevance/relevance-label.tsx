"use client";

import { Button } from "@/components/ui/button";
import { draft } from "@/lib/copy";
import { EARLIER_TOPIC, NOT_RELEVANT_HELP } from "@/lib/relevance/messages";
import { LABEL_WORDS } from "@/lib/relevance/types";
import { useRelevance } from "./relevance-provider";

/**
 * A paper's verdict as a word, its reason, and, for an old one, a line saying so and a button to
 * check again. Always the word, never colour alone, and not yellow (yellow is evidence, D17).
 */
export function RelevanceLabel({ paperId }: { paperId: string }) {
  const relevance = useRelevance();
  const verdict = relevance?.verdicts.get(paperId);
  if (!relevance || !verdict) return null;
  const old = relevance.isStale(paperId);
  return (
    <div className="flex flex-col gap-1 text-xs" data-testid="relevance-label">
      <p>
        <span className="font-semibold" data-testid="relevance-word">
          {LABEL_WORDS[verdict.label]}
        </span>
        {old && (
          <span className="text-graphite" data-testid="relevance-earlier">
            {" · "}
            {EARLIER_TOPIC}
          </span>
        )}
      </p>
      <p className="text-graphite">{verdict.reason}</p>
      {verdict.label === "not_relevant" && <p className="text-graphite">{NOT_RELEVANT_HELP}</p>}
      {old && (
        <Button
          variant="outline"
          size="xs"
          className="self-start"
          disabled={relevance.run !== null}
          onClick={() => relevance.recheck(paperId)}
        >
          {draft("Check again")}
        </Button>
      )}
    </div>
  );
}

/** The "Check papers against my topic" button, with progress and Stop while it runs. */
export function CheckPapersButton() {
  const relevance = useRelevance();
  if (!relevance) return null;
  const { run, due, topicText } = relevance;
  if (run) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p role="status" className="text-sm" data-testid="relevance-progress">
          {draft(`Checking papers: ${Math.min(run.done, run.total)} of ${run.total} done`)}
        </p>
        <Button variant="outline" size="sm" onClick={relevance.stop} disabled={run.stopping}>
          {run.stopping ? draft("Stopping after this call") : draft("Stop")}
        </Button>
      </div>
    );
  }
  const noTopic = !topicText || topicText.trim() === "";
  return (
    <div className="flex flex-col gap-2">
      {due.length > 0 && (
        <Button
          size="sm"
          disabled={noTopic}
          onClick={relevance.checkDue}
          data-testid="check-relevance"
        >
          {draft(`Check papers against my topic (${due.length})`)}
        </Button>
      )}
      {noTopic && due.length > 0 && (
        <p className="text-graphite text-xs">{draft("Write what you are researching first.")}</p>
      )}
      {relevance.notice && (
        <p role="status" className="text-graphite text-xs" data-testid="relevance-notice">
          {relevance.notice}
        </p>
      )}
    </div>
  );
}
