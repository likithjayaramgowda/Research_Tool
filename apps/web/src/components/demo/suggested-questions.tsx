"use client";

import { useConversation } from "@/components/litlens/conversation-provider";
import { Button } from "@/components/ui/button";
import { draft } from "@/lib/copy";
import { listSuggestedQuestions } from "@/lib/demo/library";
import { useDemoRead } from "./use-demo-read";

/**
 * Questions whose answers were prepared in advance. Choosing one asks it like any other; the API
 * serves the stored answer without charging it or calling a model (D24c). With none published,
 * or if they cannot be read, nothing is shown: the question box still works.
 */
export function SuggestedQuestions() {
  const { ask, busy } = useConversation();
  const { data } = useDemoRead(listSuggestedQuestions);
  if (!data?.length) return null;
  return (
    <section className="flex flex-col gap-3" aria-labelledby="suggested-heading">
      <h2 id="suggested-heading" className="text-lg">
        {draft("Suggested questions")}
      </h2>
      <p className="text-graphite text-sm">
        {draft("Their answers were prepared in advance, so they do not use your questions.")}
      </p>
      <ul className="flex max-w-2xl flex-col items-start gap-2">
        {data.map((question) => (
          <li key={question} className="max-w-full">
            <Button
              variant="outline"
              className="h-auto max-w-full justify-start py-2 text-left whitespace-normal"
              disabled={busy}
              onClick={() => ask(question)}
              data-testid="suggested-question"
            >
              {question}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
