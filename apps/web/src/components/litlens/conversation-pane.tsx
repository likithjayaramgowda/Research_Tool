"use client";

import { useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { GapsTab } from "@/components/gaps/gaps-tab";
import { useGaps } from "@/components/gaps/gaps-provider";
import { CardsTab } from "@/components/cards/cards-tab";
import { useCards } from "@/components/cards/cards-provider";
import { SuggestedQuestions } from "@/components/demo/suggested-questions";
import { useLibrary } from "@/components/library/library-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { questionsLeftText } from "@/lib/auth/activity";
import { draft } from "@/lib/copy";
import { NEUTRAL_EXAMPLE, exampleQuestion } from "@/lib/demo/examples";
import { answer, gapCheck, papers } from "@/lib/fixtures";
import type { MentionPaper } from "@/lib/questions/mentions";
import { Answer } from "./answer";
import { useConversation } from "./conversation-provider";
import { EmptyState } from "./empty-state";
import { GapGrid } from "./gap-grid";
import { PaperCard } from "./paper-card";
import { QuestionBox } from "./question-box";
import { QuestionTurn } from "./question-turn";

/** The longest question the API takes (api: litlens_core.answer.settings.MAX_QUESTION_CHARS). */
const MAX_QUESTION = 500;

/** The middle pane: ask a question and read the answers. */
export function ConversationPane() {
  const { turns, busy, ask, scope, sample } = useConversation();
  const cards = useCards();
  const gaps = useGaps();
  const session = useSession();
  const library = useLibrary();
  const topics = useTopics();
  const emptyTopic =
    (topics?.topics?.length ?? 0) > 1 &&
    library?.papers?.length === 0 &&
    library.uploads.length === 0;
  const [text, setText] = useState("");
  /** Papers named with @ (D37). They stay after asking, for follow-ups; each chip has a remove. */
  const [mentioned, setMentioned] = useState<MentionPaper[]>([]);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy) return;
    ask(question, mentioned);
    setText("");
  };

  const left = session?.allowance ? questionsLeftText(session.allowance) : null;
  const demo = scope === "demo" && !sample;
  const firstAnswered = turns.find((turn) => turn.answer?.status === "answered")?.id;
  const answers = (
    <>
      <form className="flex flex-col items-start gap-3" onSubmit={submit}>
        <label htmlFor="question" className="text-sm font-semibold">
          {scope === "demo" ? draft("Ask the demo papers") : draft("Ask your papers")}
        </label>
        <QuestionBox
          id="question"
          scope={scope}
          value={text}
          onChange={setText}
          chosen={mentioned}
          onChosen={setMentioned}
          maxLength={MAX_QUESTION}
          placeholder={demo ? exampleQuestion(topics?.current?.slug) : NEUTRAL_EXAMPLE}
        />
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Button type="submit" disabled={busy || text.trim() === ""}>
            {busy ? draft("Asking") : "Ask"}
          </Button>
          {left && (
            <span className="text-graphite text-xs" data-testid="questions-left">
              {left}
            </span>
          )}
        </div>
      </form>

      {demo && <SuggestedQuestions />}

      {scope !== "demo" && turns.length === 0 && (
        <EmptyState
          title={emptyTopic ? draft("This topic has no papers yet.") : draft("Ask a question.")}
          description={
            emptyTopic
              ? draft("Add one in the library, or switch to a topic that has papers.")
              : draft(
                  "Every sentence of the answer points to the passage it came from. If the papers do not say, LitLens says so.",
                )
          }
        />
      )}
      {/* Newest first, so the answer to what you just asked sits under the box you typed in. */}
      <section className="flex flex-col gap-6" aria-label={draft("Answers")}>
        {[...turns].reverse().map((turn) => (
          <QuestionTurn key={turn.id} turn={turn} hint={turn.id === firstAnswered} />
        ))}
      </section>
      {sample && (
        <section className="flex flex-col gap-3" aria-label={draft("Sample answer")}>
          <p className="text-graphite text-sm" data-testid="sample-note">
            {draft("Sample answer, written by hand. Questions you ask are answered live.")}
          </p>
          <Answer answer={answer} />
        </section>
      )}
    </>
  );
  // Gaps are not built yet (slice 3.4), so real papers get no tab for them: sample data beside a
  // student's own papers would read as being about them. Only the invented desk at /design/desk,
  // where everything is sample, still shows them. Paper cards are real (slice 3.1): a student's
  // own library always has the tab; a demo topic has it only once it has published cards, so a
  // public page never shows an empty or invented one.
  if (!sample) {
    if (!cards || !(cards.canMake || cards.cards.size > 0)) {
      return <div className="flex flex-col gap-6">{answers}</div>;
    }
    return (
      <Tabs defaultValue="answers" className="gap-6">
        <TabsList>
          <TabsTrigger value="answers">Answers</TabsTrigger>
          <TabsTrigger value="cards">Paper cards</TabsTrigger>
          {gaps && <TabsTrigger value="gaps">Research gaps</TabsTrigger>}
        </TabsList>
        <TabsContent value="answers" className="flex flex-col gap-6">
          {answers}
        </TabsContent>
        <TabsContent value="cards" className="flex flex-col gap-6">
          <CardsTab />
        </TabsContent>
        {gaps && (
          <TabsContent value="gaps" className="flex flex-col gap-6">
            <GapsTab />
          </TabsContent>
        )}
      </Tabs>
    );
  }

  return (
    <Tabs defaultValue="answers" className="gap-6">
      <TabsList>
        <TabsTrigger value="answers">Answers</TabsTrigger>
        <TabsTrigger value="cards">Paper cards</TabsTrigger>
        <TabsTrigger value="gaps">Gaps</TabsTrigger>
      </TabsList>

      <TabsContent value="answers" className="flex flex-col gap-6">
        {answers}
      </TabsContent>

      <TabsContent value="cards" className="flex flex-col gap-6">
        {papers.map((paper) => (
          <PaperCard key={paper.id} paper={paper} />
        ))}
      </TabsContent>

      <TabsContent value="gaps" className="flex flex-col gap-4">
        <h2 className="text-lg">Gap Check</h2>
        <p className="text-graphite text-sm" data-testid="sample-note">
          {draft("Sample data. Gap Check is built in a later slice.")}
        </p>
        <GapGrid data={gapCheck} />
        <EmptyState
          title={draft("Check your own idea.")}
          description={draft("Describe your idea and LitLens will check it against your papers.")}
        />
      </TabsContent>
    </Tabs>
  );
}
