"use client";

import { useCitationStyle } from "@/components/citation/citation-style-provider";
import { shortName } from "@/lib/citation";
import { CARD_FIELDS, type CardData } from "@/lib/cards/types";
import { draft } from "@/lib/copy";
import type { Paper } from "@/lib/types";
import { CardText } from "./card-text";

interface CardsTableProps {
  papers: Paper[];
  cards: ReadonlyMap<string, CardData>;
  /** What a paper without a card shows: the button that makes one, or nothing. */
  missing: (paper: Paper) => React.ReactNode;
}

/**
 * One row per paper, a column for each field and one for the year. The first column stays in
 * place while the rest scrolls sideways. A paper without a card shows the button that makes it.
 * (On a phone the page shows stacked cards instead of this table; see CardsTab.)
 */
export function CardsTable({ papers, cards, missing }: CardsTableProps) {
  const { style } = useCitationStyle();
  return (
    <div
      role="region"
      aria-label={draft("Comparison of papers")}
      tabIndex={0}
      className="sheet overflow-x-auto"
    >
      <table className="w-full min-w-[64rem] border-separate border-spacing-0 text-left text-sm">
        <thead>
          <tr>
            <th
              scope="col"
              className="bg-sheet border-rule text-graphite sticky left-0 z-10 w-48 border-b px-4 py-3 font-semibold"
            >
              {draft("Paper")}
            </th>
            <th
              scope="col"
              className="border-rule text-graphite w-16 border-b px-4 py-3 font-semibold"
            >
              {draft("Year")}
            </th>
            {CARD_FIELDS.map(({ key, label }) => (
              <th
                key={key}
                scope="col"
                className="border-rule text-graphite w-64 border-b px-4 py-3 font-semibold"
              >
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {papers.map((paper, index) => {
            const card = cards.get(paper.id);
            return (
              <tr key={paper.id} className="align-top" data-testid="table-row">
                <th
                  scope="row"
                  className="bg-sheet border-rule sticky left-0 z-10 border-b px-4 py-4 font-semibold"
                >
                  <span className="font-heading block leading-snug">{paper.title}</span>
                  <span className="text-graphite block text-xs font-normal">
                    {shortName(paper, style)}
                  </span>
                </th>
                <td className="border-rule border-b px-4 py-4">
                  {paper.year ?? <span className="text-graphite">—</span>}
                </td>
                {card ? (
                  CARD_FIELDS.map(({ key }) => (
                    <td key={key} className="border-rule border-b px-4 py-4">
                      <CardText
                        sentences={card.fields[key]}
                        number={index + 1}
                        prefix="table-"
                        leftOut={card.leftOut.includes(key)}
                      />
                    </td>
                  ))
                ) : (
                  <td colSpan={CARD_FIELDS.length} className="border-rule border-b px-4 py-4">
                    {missing(paper) ?? (
                      <span className="text-graphite text-sm italic">
                        {draft("No card for this paper yet.")}
                      </span>
                    )}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
