"use client";

import { XIcon } from "lucide-react";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { useCitationStyle } from "@/components/citation/citation-style-provider";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { shortName, sourceName } from "@/lib/citation";
import { draft } from "@/lib/copy";
import type { Paper, Passage } from "@/lib/types";
import { useConversation } from "./conversation-provider";
import { SourcePassage } from "./source-passage";
import { SourceSheet } from "./source-sheet";

// PDF.js is large: it and the viewer are fetched the first time a drawer needs them.
const PdfViewer = dynamic(() => import("./pdf-viewer"), {
  ssr: false,
  loading: () => (
    <p role="status" className="text-graphite p-4 text-sm">
      {draft("Opening the PDF")}
    </p>
  ),
});

/** What the drawer shows: a cited passage, or a paper opened from the library. */
export type SourceView =
  { kind: "passage"; passage: Passage; paper?: Paper } | { kind: "paper"; paperId: string };

const WIDE = "(min-width: 1024px)";

export function useWide(): boolean {
  return useSyncExternalStore(
    (changed) => {
      const query = window.matchMedia(WIDE);
      query.addEventListener("change", changed);
      return () => query.removeEventListener("change", changed);
    },
    () => window.matchMedia(WIDE).matches,
    () => true,
  );
}

/** The cited passage in words. Closed while the page shows it highlighted; open when it cannot. */
function PassageText({
  passage,
  paper,
  found,
}: {
  passage: Passage;
  paper?: Paper;
  found: boolean | null;
}) {
  const [chosen, setChosen] = useState<boolean | null>(null);
  const open = chosen ?? found === false;
  return (
    <div className="border-rule border-b px-4 py-2">
      {found === false && (
        <p className="text-graphite mb-1 text-xs" data-testid="no-highlight">
          {draft("This passage could not be highlighted on the page. Here is its text.")}
        </p>
      )}
      <details open={open}>
        <summary
          className="cursor-pointer rounded-md text-sm font-semibold"
          onClick={(event) => {
            event.preventDefault();
            setChosen(!open);
          }}
        >
          {draft("Passage text")}
        </summary>
        <div
          className="max-h-48 overflow-x-hidden overflow-y-auto px-1 py-2"
          tabIndex={0}
          role="region"
          aria-label={draft("Passage text")}
        >
          <SourcePassage passage={passage} paper={paper} />
        </div>
      </details>
    </div>
  );
}

function PassageBody({ passage, paper }: { passage: Passage; paper?: Paper }) {
  const { style } = useCitationStyle();
  const [found, setFound] = useState<boolean | null>(null);
  const report = useCallback((value: boolean) => setFound(value), []);
  const pages = passage.pageEnd
    ? `pages ${passage.page} to ${passage.pageEnd}`
    : `page ${passage.page}`;
  return (
    <>
      {paper && (
        <header className="border-rule border-b px-4 pb-2">
          <h3 className="font-heading text-sm leading-snug wrap-anywhere">
            {paper.title || draft("Untitled paper")}
          </h3>
          {sourceName(paper, style) === shortName(paper, style) && (
            <p className="text-graphite mt-1 text-xs">{shortName(paper, style)}</p>
          )}
        </header>
      )}
      {/* Announces the change to screen-reader users; sighted users see the highlight. */}
      <p className="sr-only" aria-live="polite">
        {`Source in focus, ${pages}: ${passage.text}`}
      </p>
      <PassageText passage={passage} paper={paper} found={found} />
      <PdfViewer paperId={passage.paperId} passage={passage} onHighlight={report} />
    </>
  );
}

function Body({ view }: { view: SourceView }) {
  const { sample, papers, passages } = useConversation();
  // The sample desk has no files behind it: it shows its passages as text.
  if (sample) {
    return <SourceSheet bare papers={papers} passages={passages} className="min-h-0 flex-1" />;
  }
  if (view.kind === "paper") return <PdfViewer key={view.paperId} paperId={view.paperId} />;
  return <PassageBody key={view.passage.id} passage={view.passage} paper={view.paper} />;
}

interface SourceDrawerProps {
  view: SourceView | null;
  onClose: () => void;
  /** What to give the focus back to when the drawer closes: the chip, or the library entry. */
  returnTo: React.RefObject<HTMLElement | null>;
}

/**
 * The source drawer (D38), closed until a citation or a paper is chosen. On a wide screen it is a
 * panel beside the conversation, so the answer stays readable and another chip can be chosen;
 * on a narrow one it covers the screen. Esc or its button closes it.
 */
export function SourceDrawer({ view, onClose, returnTo }: SourceDrawerProps) {
  const wide = useWide();
  const heading = useRef<HTMLHeadingElement>(null);
  const open = view !== null;
  const key = !view ? null : view.kind === "paper" ? view.paperId : view.passage.id;

  useEffect(() => {
    if (wide && key !== null) heading.current?.focus({ preventScroll: true });
  }, [wide, key]);

  useEffect(() => {
    if (!wide || !open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [wide, open, onClose]);

  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) returnTo.current?.focus();
    wasOpen.current = open;
  }, [open, returnTo]);

  const close = (
    <Button variant="ghost" size="icon-sm" aria-label={draft("Close source")} onClick={onClose}>
      <XIcon aria-hidden />
    </Button>
  );

  if (!wide) {
    return (
      <Sheet open={open} onOpenChange={(next) => !next && onClose()}>
        <SheetContent
          side="bottom"
          className="gap-0 p-0 data-[side=bottom]:h-dvh"
          showCloseButton={false}
          finalFocus={returnTo}
        >
          <div className="flex items-center justify-between gap-3 px-4 py-2">
            <SheetTitle className="text-lg">Source</SheetTitle>
            {close}
          </div>
          <SheetDescription className="sr-only">
            {draft("The paper, and the passage your citation points to")}
          </SheetDescription>
          {view && <Body view={view} />}
        </SheetContent>
      </Sheet>
    );
  }
  if (!view) return null;
  return (
    <aside aria-label="Source" className="flex min-h-0 min-w-0 flex-col p-4 pl-0">
      <div className="sheet flex min-h-0 flex-1 flex-col overflow-hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-2">
          <h2 ref={heading} tabIndex={-1} className="rounded-md text-lg">
            Source
          </h2>
          {close}
        </div>
        <Body view={view} />
      </div>
    </aside>
  );
}
