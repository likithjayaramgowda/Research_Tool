"use client";

import { XIcon } from "lucide-react";
import { useId, useLayoutEffect, useRef, useState } from "react";

import { Textarea } from "@/components/ui/textarea";
import { mentionName } from "@/lib/citation";
import { draft } from "@/lib/copy";
import {
  MAX_MENTIONS,
  type MentionPaper,
  activeMention,
  insertName,
  matchingPapers,
} from "@/lib/questions/mentions";
import { cn } from "@/lib/utils";
import { useMentionPapers } from "./use-mention-papers";

/**
 * The question box, with "@" to ask about particular papers (D37).
 *
 * Typing "@" opens a list under the box; typing more filters it. The cursor never leaves the box:
 * the up and down arrows move through the list, Enter or Tab adds the paper, Escape closes the
 * list. A screen reader is told the same things (aria-activedescendant for the option under the
 * arrows, a status line for how many there are). Each chosen paper is a chip that can be removed.
 */
export function QuestionBox({
  id,
  scope,
  value,
  onChange,
  chosen,
  onChosen,
  maxLength,
  placeholder,
}: {
  id: string;
  scope: "library" | "demo";
  value: string;
  onChange: (value: string) => void;
  chosen: MentionPaper[];
  onChosen: (chosen: MentionPaper[]) => void;
  maxLength: number;
  placeholder: string;
}) {
  const listId = useId();
  const hintId = useId();
  const box = useRef<HTMLTextAreaElement>(null);
  const [caret, setCaret] = useState(0);
  const [focused, setFocused] = useState(false);
  /** Where the "@" was when Escape closed its list, so it stays closed. */
  const [dismissed, setDismissed] = useState<number | null>(null);
  const [highlighted, setHighlighted] = useState(0);
  const [said, setSaid] = useState("");
  const moveCaret = useRef<number | null>(null);

  const typed = activeMention(value, caret);
  const { papers, failed } = useMentionPapers(scope, typed !== null);
  const full = chosen.length >= MAX_MENTIONS;
  const matches = typed && papers && !full ? matchingPapers(papers, typed.query, chosen) : [];
  // Words with a space that match nothing are the rest of the sentence, not a paper's name.
  const open =
    focused &&
    typed !== null &&
    typed.start !== dismissed &&
    (matches.length > 0 || !typed.query.includes(" "));
  const current = Math.min(highlighted, Math.max(matches.length - 1, 0));
  const optionId = (index: number) => `${listId}-${index}`;

  const note = !open
    ? null
    : full
      ? draft(`You can choose at most ${MAX_MENTIONS} papers. Remove one to add another.`)
      : failed
        ? draft("The papers could not be read.")
        : papers === null
          ? draft("Loading the papers")
          : papers.length === 0
            ? draft("No paper is ready yet.")
            : matches.length === 0
              ? draft("No ready paper matches.")
              : null;

  useLayoutEffect(() => {
    if (moveCaret.current === null) return;
    box.current?.setSelectionRange(moveCaret.current, moveCaret.current);
    moveCaret.current = null;
  }, [value]);

  const choose = (paper: MentionPaper) => {
    if (!typed) return;
    const next = insertName(value, typed, paper.title);
    const text = next.text.slice(0, maxLength);
    onChange(text);
    onChosen([...chosen, paper]);
    setCaret(Math.min(next.caret, text.length));
    moveCaret.current = Math.min(next.caret, text.length);
    setHighlighted(0);
    setSaid(draft(`Added ${paper.title}.`));
  };

  const remove = (paper: MentionPaper) => {
    onChosen(chosen.filter((p) => p.id !== paper.id));
    setSaid(draft(`Removed ${paper.title}.`));
    box.current?.focus();
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (!open || !typed || event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault(); // this Escape is for the list, not for anything behind it
      event.stopPropagation();
      setDismissed(typed.start);
      return;
    }
    if (matches.length === 0) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setHighlighted((current + step + matches.length) % matches.length);
    } else if ((event.key === "Enter" || event.key === "Tab") && !event.shiftKey) {
      event.preventDefault();
      choose(matches[current]);
    }
  };

  useLayoutEffect(() => {
    if (open) document.getElementById(`${listId}-${current}`)?.scrollIntoView({ block: "nearest" });
  }, [open, current, listId]);

  return (
    <div className="flex w-full max-w-2xl flex-col gap-2">
      {/* Above the box, so the open list never hides what is already chosen. */}
      {chosen.length > 0 && (
        <ul
          className="flex flex-wrap items-center gap-2"
          aria-label={draft("Asking only these papers")}
        >
          {chosen.map((paper) => (
            <li
              key={paper.id}
              className="border-input bg-sheet flex max-w-full items-center gap-1 rounded-md border py-0.5 pr-0.5 pl-2 text-xs font-semibold"
              data-testid="mention-chip"
              title={paper.title}
            >
              <span className="truncate">@{mentionName(paper.title)}</span>
              <button
                type="button"
                onClick={() => remove(paper)}
                className="hover:bg-muted focus-visible:ring-ring flex size-6 shrink-0 items-center justify-center rounded-sm outline-none focus-visible:ring-2"
                aria-label={draft(`Remove ${paper.title}`)}
              >
                <XIcon className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="relative">
        <Textarea
          ref={box}
          id={id}
          value={value}
          maxLength={maxLength}
          placeholder={placeholder}
          aria-autocomplete="list"
          aria-controls={matches.length && open ? listId : undefined}
          aria-activedescendant={matches.length && open ? optionId(current) : undefined}
          aria-describedby={hintId}
          onChange={(event) => {
            onChange(event.target.value);
            setCaret(event.target.selectionStart);
            setHighlighted(0);
            if (!event.target.value.includes("@")) setDismissed(null);
          }}
          onSelect={(event) => setCaret(event.currentTarget.selectionStart)}
          onKeyDown={onKeyDown}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
        />
        {open && (
          <div
            className="border-input bg-sheet absolute top-full right-0 left-0 z-20 mt-1 rounded-md border shadow-md"
            // A press in the list must not take the cursor out of the box.
            onMouseDown={(event) => event.preventDefault()}
            data-testid="mention-picker"
          >
            {matches.length > 0 && (
              <ul
                id={listId}
                role="listbox"
                aria-label={draft("Papers to ask about")}
                // A list that scrolls must be focusable. Focus normally never goes to it: the
                // arrows in the box move through it.
                tabIndex={0}
                className="max-h-60 overflow-y-auto py-1"
              >
                {matches.map((paper, index) => (
                  <li
                    key={paper.id}
                    id={optionId(index)}
                    role="option"
                    aria-selected={index === current}
                    onClick={() => choose(paper)}
                    onMouseMove={() => setHighlighted(index)}
                    className={cn(
                      "cursor-pointer border-l-2 px-3 py-2",
                      index === current ? "border-foreground bg-muted" : "border-transparent",
                    )}
                  >
                    <span className="block text-sm font-semibold">{mentionName(paper.title)}</span>
                    {mentionName(paper.title) !== paper.title && (
                      <span
                        className={cn(
                          "block truncate text-xs",
                          // Grey on the highlighted row is too faint to read.
                          index !== current && "text-graphite",
                        )}
                      >
                        {paper.title}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {note && <p className="text-graphite px-3 py-2 text-sm">{note}</p>}
          </div>
        )}
      </div>
      <p id={hintId} className="text-graphite text-xs">
        {draft("Type @ to ask about particular papers.")}
      </p>
      <p role="status" className="sr-only" data-testid="mention-status">
        {open && matches.length > 0
          ? draft(
              `${matches.length} ${matches.length === 1 ? "paper" : "papers"}. Up and down arrows to move, Enter to add, Escape to close.`,
            )
          : (note ?? said)}
      </p>
    </div>
  );
}
