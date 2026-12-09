"use client";

import { useRef, useState } from "react";

import { useConversation } from "@/components/litlens/conversation-provider";
import { Button } from "@/components/ui/button";
import { draft } from "@/lib/copy";
import { listSuggestedQuestions } from "@/lib/demo/library";
import { useDemoRead } from "./use-demo-read";

/**
 * Questions whose answers were prepared in advance. Choosing one asks it like any other; the API
 * serves the stored answer without charging it or calling a model (D24c). With none published,
 * or if they cannot be read, nothing is shown: the question box still works.
 *
 * On an empty page the list is simply there. Once something has been asked it waits behind a
 * button, opened by click, tap or keyboard, never by hover (D38).
 */
export function SuggestedQuestions() {
  const { ask, busy, turns } = useConversation();
  const { data } = useDemoRead(listSuggestedQuestions);
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  if (!data?.length) return null;
  const empty = turns.length === 0;

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  const list = (
    <section
      id="suggested-questions"
      className="flex flex-col gap-3"
      aria-labelledby="suggested-heading"
    >
      <h2 id="suggested-heading" className={empty ? "text-lg" : "sr-only"}>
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
              onClick={() => {
                if (!empty) close();
                ask(question);
              }}
              data-testid="suggested-question"
            >
              {question}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
  if (empty) return list;
  return (
    <div
      className="flex flex-col items-start gap-3"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        event.preventDefault(); // this Escape is for the panel, not for anything behind it
        close();
      }}
    >
      <Button
        ref={button}
        variant="outline"
        size="sm"
        aria-expanded={open}
        aria-controls={open ? "suggested-questions" : undefined}
        onClick={() => setOpen(!open)}
      >
        {draft("Suggested questions")}
      </Button>
      {open && list}
    </div>
  );
}
