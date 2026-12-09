"use client";

import { useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { SuggestedQuestions } from "@/components/demo/suggested-questions";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { questionsLeftText } from "@/lib/auth/activity";
import { draft } from "@/lib/copy";
import { answer, gapCheck, papers } from "@/lib/fixtures";
import { Answer } from "./answer";
import { useConversation } from "./conversation-provider";
import { EmptyState } from "./empty-state";
import { GapGrid } from "./gap-grid";
import { PaperCard } from "./paper-card";
import { QuestionTurn } from "./question-turn";

/** The longest question the API takes (api: litlens_core.answer.settings.MAX_QUESTION_CHARS). */
const MAX_QUESTION = 500;

/** The middle pane: ask a question, and (outside the demo) read paper cards and gaps. */
export function ConversationPane() {
  const { turns, busy, ask, scope, sample } = useConversation();
  const session = useSession();
  const [text, setText] = useState("");

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy) return;
    ask(question);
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
        <Textarea
          id="question"
          value={text}
          onChange={(event) => setText(event.target.value)}
          maxLength={MAX_QUESTION}
          placeholder={
            demo
              ? draft("For example, how can hallucinations be detected?")
              : draft("For example, does irregular sleep affect attention?")
          }
          className="max-w-2xl"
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
          title={draft("Ask a question.")}
          description={draft(
            "Every sentence of the answer points to the passage it came from. If the papers do not say, LitLens says so.",
          )}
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
  // The demo has real papers and answers but no cards or gaps yet, so it gets no tabs for them:
  // sample data beside real papers would read as being about them.
  if (demo) return <div className="flex flex-col gap-6">{answers}</div>;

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
        <p className="text-graphite text-sm" data-testid="sample-note">
          {draft("Sample data. Paper cards are built in a later slice.")}
        </p>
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
