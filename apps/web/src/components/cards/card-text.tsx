"use client";

import { useCitationStyle } from "@/components/citation/citation-style-provider";
import { AnswerSentence } from "@/components/litlens/answer";
import { CitationChip } from "@/components/litlens/citation-chip";
import { useConversation } from "@/components/litlens/conversation-provider";
import { inTextLabel, sourceName, styleInfo } from "@/lib/citation";
import { draft } from "@/lib/copy";
import { CHECK_THIS_ONE } from "@/lib/cards/messages";
import { LEFT_OUT, NOT_FOUND, type CardSentenceData } from "@/lib/cards/types";

interface CardTextProps {
  /** The field's sentences. Empty: the passages did not support one. */
  sentences: CardSentenceData[];
  /** This paper's place in the list, for the numbered citation styles. */
  number: number;
  /** Keeps chip ids unique when the same card is drawn twice (the table and the stacked view). */
  prefix?: string;
  /** The field was written and then taken out by a check: say so, not "not found". */
  leftOut?: boolean;
}

/**
 * One field of a card: its sentences with their citation chips, or the plain statement that the
 * passages did not support the field. Never anything in between: an uncited sentence has no
 * place here.
 */
export function CardText({ sentences, number, prefix = "", leftOut = false }: CardTextProps) {
  const { style } = useCitationStyle();
  const { passages, papers } = useConversation();
  if (sentences.length === 0) {
    return (
      <span className="text-graphite text-sm italic">{draft(leftOut ? LEFT_OUT : NOT_FOUND)}</span>
    );
  }
  return (
    <>
      {sentences.map((sentence) => {
        const chips = sentence.citations.flatMap((id) => {
          const passage = passages.find((p) => p.id === id);
          const paper = passage && papers.find((p) => p.id === passage.paperId);
          if (!passage || !paper) return [];
          const label = inTextLabel(paper, passage.page, style, number);
          const accessibleName =
            styleInfo(style).kind === "numbered"
              ? `Source: ${label}, ${sourceName(paper, style)}`
              : `Source: ${label}`;
          return [
            <CitationChip
              key={id}
              passageId={id}
              sentenceId={`${prefix}${sentence.id}`}
              label={label}
              accessibleName={accessibleName}
            />,
          ];
        });
        return (
          <span key={sentence.id}>
            <AnswerSentence id={`${prefix}${sentence.id}`} text={sentence.text} chips={chips} />
            {sentence.note && (
              <span className="text-graphite block text-xs italic" data-testid="card-note">
                {CHECK_THIS_ONE} {sentence.note}
              </span>
            )}
          </span>
        );
      })}
    </>
  );
}
