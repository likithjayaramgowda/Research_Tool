"use client";

import { EmptyState } from "@/components/litlens/empty-state";
import { Button } from "@/components/ui/button";
import { draft } from "@/lib/copy";
import { EARLIER_SET, STATED_HELP } from "@/lib/gaps/messages";
import {
  GAP_CHECK_BUILT,
  IDEAS_CAUTION,
  IDEAS_HEADING,
  NO_STATED_GAPS,
  basedOnEarlierSet,
} from "@/lib/gaps/types";
import { useGaps } from "./gaps-provider";

/**
 * "Research gaps" for a student's own topic. Two parts, kept apart: what the authors say (their own
 * words, with a short label) and the ideas LitLens suggests from them (never the authors').
 */
export function GapsTab() {
  const gaps = useGaps();
  if (!gaps) return null;
  const { papers, stated, ideas, working, notice } = gaps;
  if (papers.length === 0) {
    return (
      <EmptyState
        title={draft("No research gaps yet.")}
        description={draft(
          "Add a paper to the library. When it is ready, you can look for its gaps.",
        )}
      />
    );
  }
  const idle = working === null;
  return (
    <div className="flex flex-col gap-8" data-testid="gaps-tab">
      <section className="flex flex-col gap-4" aria-labelledby="stated-gaps-heading">
        <div className="flex flex-col gap-1">
          <h2 id="stated-gaps-heading" className="text-lg">
            {draft("What the authors say")}
          </h2>
          <p className="text-graphite text-sm">{STATED_HELP}</p>
        </div>
        <ul className="flex flex-col gap-4">
          {papers.map((paper) => {
            const found = stated.get(paper.id);
            return (
              <li key={paper.id} className="sheet flex flex-col gap-3 p-4">
                <h3 className="font-heading text-sm font-semibold">{paper.title}</h3>
                {found === undefined && (
                  <Button
                    variant="outline"
                    size="sm"
                    className="self-start"
                    disabled={!idle}
                    onClick={() => gaps.findFor(paper.id)}
                    aria-label={`${draft("Find stated gaps")}: ${paper.title}`}
                  >
                    {working === paper.id ? draft("Looking for gaps") : draft("Find stated gaps")}
                  </Button>
                )}
                {found !== undefined && found.items.length === 0 && (
                  <p className="text-graphite text-sm">{NO_STATED_GAPS}</p>
                )}
                {found?.items.map((item) => (
                  <figure key={item.chunk + item.quote} className="flex flex-col gap-1">
                    <p className="text-sm font-semibold">{item.label}</p>
                    <blockquote className="border-rule border-l-2 pl-3 text-sm">
                      {item.quote}
                    </blockquote>
                    {item.page !== null && (
                      <figcaption className="text-graphite text-xs">
                        {draft("Page")} {item.page}
                      </figcaption>
                    )}
                  </figure>
                ))}
              </li>
            );
          })}
        </ul>
      </section>

      <section className="flex flex-col gap-4" aria-labelledby="ideas-heading">
        <div className="flex flex-col gap-1">
          <h2 id="ideas-heading" className="text-lg">
            {IDEAS_HEADING}
          </h2>
          <p className="text-graphite text-sm">{IDEAS_CAUTION}</p>
        </div>
        {ideas && basedOnEarlierSet(ideas, gaps.readyIds) && (
          <p className="text-graphite text-sm" data-testid="ideas-earlier">
            {EARLIER_SET}
          </p>
        )}
        {ideas?.ideas.map((idea) => (
          <article key={idea.idea} className="sheet flex flex-col gap-2 p-4">
            <p className="text-sm font-semibold">{idea.idea}</p>
            <p className="text-sm">{idea.why}</p>
            <ul className="flex flex-col gap-1">
              {idea.quotes.map((q) => (
                <li
                  key={q.chunk + q.quote}
                  className="text-graphite border-rule border-l-2 pl-3 text-xs"
                >
                  {q.quote}
                </li>
              ))}
            </ul>
            {GAP_CHECK_BUILT && <Button size="sm">{draft("Check this idea")}</Button>}
          </article>
        ))}
        <Button
          variant="outline"
          size="sm"
          className="self-start"
          disabled={!idle || !gaps.canMakeIdeas}
          onClick={() => gaps.makeIdeas()}
        >
          {working === "ideas"
            ? draft("Making ideas")
            : ideas
              ? draft("Make ideas again")
              : draft("Suggest ideas")}
        </Button>
        {!gaps.canMakeIdeas && (
          <p className="text-graphite text-xs">
            {draft("Ideas need the stated gaps of at least 3 papers.")}
          </p>
        )}
      </section>
      {notice && (
        <p role="alert" className="text-alert text-sm">
          {notice}
        </p>
      )}
    </div>
  );
}
