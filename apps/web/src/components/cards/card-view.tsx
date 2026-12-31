"use client";

import { useCitationStyle } from "@/components/citation/citation-style-provider";
import { shortName } from "@/lib/citation";
import { CARD_FIELDS, type CardData } from "@/lib/cards/types";
import { CHECKED_BY_PERSON, NOT_DOUBLE_CHECKED, WRITTEN_BY_AI } from "@/lib/cards/messages";
import type { Paper } from "@/lib/types";
import { cn } from "@/lib/utils";
import { CardText } from "./card-text";

interface CardViewProps {
  paper: Paper;
  card: CardData;
  number: number;
  /** The paper's own button, under the card (remake). */
  action?: React.ReactNode;
  prefix?: string;
  className?: string;
}

/** One paper's card: five fields, each sentence cited. */
export function CardView({ paper, card, number, action, prefix, className }: CardViewProps) {
  const { style } = useCitationStyle();
  return (
    <article className={cn("sheet px-6 py-6 sm:px-8", className)} data-testid="paper-card">
      <h3 className="font-heading text-lg leading-snug">{paper.title}</h3>
      <p className="text-graphite mt-1 text-sm">{shortName(paper, style)}</p>
      <p className="text-graphite mt-1 text-xs" data-testid="card-provenance">
        {card.checked === "person" ? CHECKED_BY_PERSON : WRITTEN_BY_AI}
        {card.checked === "none" && ` ${NOT_DOUBLE_CHECKED}`}
      </p>
      <dl className="mt-6 flex flex-col gap-6">
        {CARD_FIELDS.map(({ key, label }) => (
          <div key={key} className="flex flex-col gap-1" data-field={key}>
            <dt className="text-graphite text-sm font-semibold">{label}</dt>
            <dd className="reading m-0">
              <CardText
                sentences={card.fields[key]}
                number={number}
                prefix={prefix}
                leftOut={card.leftOut.includes(key)}
              />
            </dd>
          </div>
        ))}
      </dl>
      {action && <div className="mt-6">{action}</div>}
    </article>
  );
}
