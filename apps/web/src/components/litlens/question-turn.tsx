"use client";

import { CircleAlertIcon } from "lucide-react";

import { draft } from "@/lib/copy";
import {
  noEvidenceMessage,
  nothingRelevantNote,
  refusalMessage,
  removedNote,
  unverifiedMessage,
} from "@/lib/questions/messages";
import { visibleDraft } from "@/lib/questions/wire";
import { Answer } from "./answer";
import { type Turn, useConversation } from "./conversation-provider";

/** What was missing from the passages the model read, in its own words. Apart from the answer,
 * never cited, and in the neutral colours: neither evidence (yellow) nor an error (red). The label
 * speaks only of the passages found, because a top-10 search cannot show that something is not in
 * the papers (D35).
 *
 * Shown only with a refusal, never under an answer: there it mostly names details nobody asked
 * about. The API still sends it with an answer; the screen leaves it out. */
function NotCovered({ text }: { text: string | null | undefined }) {
  if (!text) return null;
  return (
    <aside
      className="border-rule text-graphite border-l-2 px-3 py-1 text-sm"
      data-testid="not-covered"
    >
      <span className="font-semibold">{draft("Not in the passages LitLens found:")} </span>
      {text}
    </aside>
  );
}

/** The papers named with @ that the answer could not draw on (D37): neutral, like the note above. */
function NothingRelevant({ papers }: { papers: { id: string; title: string | null }[] }) {
  return papers.map((paper) => (
    <p
      key={paper.id}
      className="border-rule text-graphite border-l-2 px-3 py-1 text-sm"
      data-testid="nothing-relevant"
    >
      {nothingRelevantNote(paper.title)}
    </p>
  ));
}

/**
 * One question and how it ended. No motion anywhere: this is reading text (D19). While the
 * answer is being written the words are shown as a DRAFT with no citations in it, because
 * nothing is checked yet; the checked answer, with its chips, replaces the draft in one step.
 */
export function QuestionTurn({ turn, hint = false }: { turn: Turn; hint?: boolean }) {
  const { scope, papers, passages } = useConversation();

  if (turn.phase === "done" && turn.answer?.status === "answered" && turn.data) {
    return (
      <div className="flex flex-col gap-2" data-testid="turn" data-status="answered">
        <Answer answer={turn.data} papers={papers} passages={passages} />
        <NothingRelevant papers={turn.answer.nothing_relevant_in ?? []} />
        {hint && (
          <p className="text-graphite px-1 text-xs" data-testid="citation-hint">
            {draft("Choose a highlighted citation to see its passage.")}
          </p>
        )}
        {turn.answer.precomputed && (
          <p className="text-graphite px-1 text-xs" data-testid="precomputed-note">
            {draft("Prepared in advance and checked by a person.")}
          </p>
        )}
        {turn.data.removed ? (
          <p className="text-graphite px-1 text-xs" data-testid="removed-note">
            {removedNote(turn.data.removed)}
          </p>
        ) : null}
      </div>
    );
  }

  const failed = turn.phase === "failed";
  const refused = turn.phase === "done" && turn.answer?.status !== "answered";
  return (
    <article
      className="sheet px-6 py-6 sm:px-8"
      data-testid="turn"
      data-status={failed ? "failed" : (turn.answer?.status ?? turn.phase)}
    >
      <h3 className="font-heading mb-4 text-lg leading-snug">{turn.question}</h3>
      {turn.phase === "searching" && (
        <p role="status" className="text-graphite text-sm">
          {draft("Searching the papers")}
        </p>
      )}
      {turn.phase === "writing" && (
        <>
          <p className="reading text-graphite" data-testid="draft">
            {visibleDraft(turn.draft)}
          </p>
          <p role="status" className="text-graphite mt-3 text-xs">
            {draft("Draft, not checked yet. Citations appear once the check is done.")}
          </p>
        </>
      )}
      {refused && (
        <div className="flex flex-col gap-3">
          <p className="reading" role="status" data-testid="refusal">
            {turn.answer?.status === "no_evidence" ? noEvidenceMessage(scope) : unverifiedMessage()}
          </p>
          <NotCovered text={turn.answer?.not_covered} />
          <NothingRelevant papers={turn.answer?.nothing_relevant_in ?? []} />
        </div>
      )}
      {failed && (
        <div className="flex items-start gap-2">
          <CircleAlertIcon className="text-alert mt-0.5 size-4 shrink-0" aria-hidden />
          <p role="alert" className="text-alert text-sm" data-testid="question-error">
            {refusalMessage(turn.errorCode ?? "network")}
          </p>
        </div>
      )}
    </article>
  );
}
