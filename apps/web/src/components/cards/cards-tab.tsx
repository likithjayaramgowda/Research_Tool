"use client";

import { useSession } from "@/components/auth/session-provider";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cardsLeftText } from "@/lib/auth/activity";
import { draft } from "@/lib/copy";
import type { Paper } from "@/lib/types";
import { EmptyState } from "@/components/litlens/empty-state";
import { CardView } from "./card-view";
import { useCards } from "./cards-provider";
import { CardsTable } from "./cards-table";

/**
 * The paper cards of the current topic (D43): a card for each paper that has one, a button for
 * each that does not, and the same cards side by side as a comparison table. Cards are made only
 * when asked for, one at a time.
 */
export function CardsTab() {
  const cards = useCards();
  const session = useSession();
  if (!cards) return null;
  const { papers, loadFailed, canMake, making, run, problems, notice } = cards;
  const left = session?.allowance ? cardsLeftText(session.allowance) : null;

  if (loadFailed && !papers) {
    return (
      <p role="alert" className="text-alert text-sm">
        {draft("The cards could not be read. Reload the page to try again.")}
      </p>
    );
  }
  if (!papers) {
    return (
      <p role="status" className="text-graphite text-sm">
        {draft("Opening the cards")}
      </p>
    );
  }
  if (papers.length === 0) {
    return (
      <EmptyState
        title={draft("No paper cards yet.")}
        description={draft("Add a paper to the library. When it is ready, you can make its card.")}
      />
    );
  }

  const missing = papers.filter((p) => !cards.cards.has(p.id));
  const makeButton = (paper: Paper, label = draft("Make card")) => (
    <div className="flex flex-col items-start gap-1">
      <Button
        variant="outline"
        size="sm"
        disabled={making !== null || run !== null}
        onClick={() => cards.make(paper.id)}
        aria-label={`${label}: ${paper.title}`}
      >
        {making === paper.id ? draft("Making the card") : label}
      </Button>
      {problems.get(paper.id) && (
        <p role="alert" className="text-alert text-sm">
          {problems.get(paper.id)}
        </p>
      )}
    </div>
  );

  return (
    <div className="flex flex-col gap-6">
      {canMake && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {run ? (
            <>
              <p role="status" className="text-sm" data-testid="card-progress">
                {draft(`Making card ${Math.min(run.done + 1, run.total)} of ${run.total}`)}
              </p>
              <Button variant="outline" size="sm" onClick={cards.stop} disabled={run.stopping}>
                {run.stopping ? draft("Stopping after this card") : draft("Stop")}
              </Button>
            </>
          ) : (
            missing.length > 0 && (
              <Button
                size="sm"
                disabled={making !== null}
                onClick={cards.makeMissing}
                data-testid="make-missing"
              >
                {draft(`Make the missing cards (${missing.length})`)}
              </Button>
            )
          )}
          {left && (
            <span className="text-graphite text-xs" data-testid="cards-left">
              {left}
            </span>
          )}
        </div>
      )}
      {notice && (
        <p role="status" className="text-graphite text-sm" data-testid="card-notice">
          {notice}
        </p>
      )}

      <Tabs defaultValue="cards" className="gap-4">
        <TabsList>
          <TabsTrigger value="cards">{draft("Cards")}</TabsTrigger>
          <TabsTrigger value="table">{draft("Comparison table")}</TabsTrigger>
        </TabsList>

        <TabsContent value="cards" className="flex flex-col gap-6">
          {papers.map((paper, index) => {
            const card = cards.cards.get(paper.id);
            return card ? (
              <CardView
                key={paper.id}
                paper={paper}
                card={card}
                number={index + 1}
                action={canMake ? makeButton(paper, draft("Remake card")) : undefined}
              />
            ) : (
              <article key={paper.id} className="sheet px-6 py-6 sm:px-8" data-testid="no-card">
                <h3 className="font-heading text-lg leading-snug">{paper.title}</h3>
                {canMake ? (
                  <div className="mt-4">{makeButton(paper)}</div>
                ) : (
                  <p className="text-graphite mt-2 text-sm">
                    {draft("No card for this paper yet.")}
                  </p>
                )}
              </article>
            );
          })}
        </TabsContent>

        <TabsContent value="table" className="flex flex-col gap-4">
          {/* A phone cannot hold six columns: it gets the cards, stacked. */}
          <div className="hidden md:block">
            <CardsTable
              papers={papers}
              cards={cards.cards}
              missing={(paper) => (canMake ? makeButton(paper) : null)}
            />
          </div>
          <div className="flex flex-col gap-6 md:hidden" data-testid="stacked-cards">
            {papers.map((paper, index) => {
              const card = cards.cards.get(paper.id);
              return card ? (
                <CardView
                  key={paper.id}
                  paper={paper}
                  card={card}
                  number={index + 1}
                  prefix="stacked-"
                />
              ) : (
                <article key={paper.id} className="sheet px-6 py-6">
                  <h3 className="font-heading text-lg leading-snug">{paper.title}</h3>
                  {canMake && <div className="mt-4">{makeButton(paper)}</div>}
                </article>
              );
            })}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
