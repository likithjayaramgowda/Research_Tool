"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { GapsProvider } from "@/components/gaps/gaps-provider";
import { RelevanceProvider } from "@/components/relevance/relevance-provider";
import { CardsProvider } from "@/components/cards/cards-provider";
import { AccountMenu } from "@/components/auth/account-menu";
import { CitationStyleSelect } from "@/components/citation/citation-style-select";
import { LibraryProvider } from "@/components/library/library-provider";
import { ThemeToggle } from "@/components/theme/theme-toggle";
import { TopicSelect } from "@/components/topics/topic-select";
import { TopicsProvider, useTopics } from "@/components/topics/topics-provider";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { draft } from "@/lib/copy";
import { cn } from "@/lib/utils";
import { ConversationPane } from "./conversation-pane";
import { ConversationProvider, useConversation } from "./conversation-provider";
import { LensProvider, useLens } from "./lens";
import { LibraryPane } from "./library-pane";
import { SourceDrawer, type SourceView, useWide } from "./source-drawer";

interface AppShellProps {
  /**
   * "library": the signed-in user's own papers. "demo": the shared demo papers.
   * "sample": invented data, for /design/desk.
   */
  workspace: "library" | "demo" | "sample";
}

/**
 * The reading desk: Library on the left, Conversation in the middle, and the source drawer, which
 * is closed until a citation or a paper is chosen (D38). Below 1024px the library becomes a drawer
 * too, and the source covers the screen.
 */
export function AppShell({ workspace }: AppShellProps) {
  const desk = (
    <ConversationProvider
      scope={workspace === "library" ? "library" : "demo"}
      sample={workspace === "sample"}
    >
      {workspace === "sample" ? (
        <LensProvider>
          <Desk workspace={workspace} />
        </LensProvider>
      ) : (
        <CardsProvider workspace={workspace}>
          <LensProvider>
            <Desk workspace={workspace} />
          </LensProvider>
        </CardsProvider>
      )}
    </ConversationProvider>
  );
  if (workspace === "sample") return desk;
  // Topics sit outside everything that depends on which one is chosen.
  return workspace === "library" ? (
    <TopicsProvider kind="own">
      <LibraryProvider>
        <RelevanceProvider>
          <GapsProvider>{desk}</GapsProvider>
        </RelevanceProvider>
      </LibraryProvider>
    </TopicsProvider>
  ) : (
    <TopicsProvider kind="demo">{desk}</TopicsProvider>
  );
}

function Desk({ workspace }: AppShellProps) {
  const sample = workspace === "sample";
  const { passages, papers } = useConversation();
  const { activeId, clear } = useLens();
  const wide = useWide();
  const switches = useTopics()?.switches ?? 0;
  const [opened, setOpened] = useState<{ id: string; at: number } | null>(null);
  // A paper opened in one topic closes when the topic changes.
  const openedPaper = opened?.at === switches ? opened.id : null;
  const [libraryOpen, setLibraryOpen] = useState(false);
  const libraryButton = useRef<HTMLButtonElement>(null);
  const returnTo = useRef<HTMLElement | null>(null);

  // So does a highlighted citation.
  useEffect(() => clear(), [switches, clear]);

  const passage = passages.find((p) => p.id === activeId);
  const view: SourceView | null = passage
    ? { kind: "passage", passage, paper: papers.find((p) => p.id === passage.paperId) }
    : openedPaper
      ? { kind: "paper", paperId: openedPaper }
      : null;

  const close = useCallback(() => {
    setOpened(null);
    clear();
  }, [clear]);

  const openPaper = (id: string) => {
    clear();
    setOpened({ id, at: switches });
  };

  // Remember what opened the drawer, to give it the focus back. (Safari does not focus a button
  // that is clicked, so asking what has the focus would not do.)
  const rememberOpener = (event: React.MouseEvent) => {
    const opener = (event.target as HTMLElement).closest<HTMLElement>(
      "[data-citation-chip], [data-opens-source]",
    );
    // A row in the phone's library drawer goes away with it: the Library button stands in.
    if (opener) returnTo.current = opener.closest("[role=dialog]") ? libraryButton.current : opener;
  };

  const library = {
    demo: workspace === "demo",
    selectedId: view?.kind === "paper" ? view.paperId : null,
  };

  return (
    <div onClickCapture={rememberOpener}>
      <div className="flex h-dvh flex-col">
        <header className="border-rule flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b px-4 py-3">
          <div className="flex items-baseline gap-3">
            <Link href="/" className="font-heading rounded-md text-lg font-semibold">
              LitLens
            </Link>
            {/* Answers, libraries and paper cards are real on both desks; the gaps tab is still a
              sample on the invented desk and says so itself. */}
            {workspace === "demo" && (
              <span className="text-graphite text-xs">{draft("Demo library")}</span>
            )}
            {sample && <span className="text-graphite text-xs">{draft("Sample library")}</span>}
            <TopicSelect className="w-40 self-center sm:w-56" />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              ref={libraryButton}
              variant="outline"
              size="sm"
              className="lg:hidden"
              onClick={() => setLibraryOpen(true)}
            >
              Library
            </Button>
            <CitationStyleSelect />
            <ThemeToggle />
            <AccountMenu />
          </div>
        </header>

        <div
          className={cn(
            "grid min-h-0 flex-1",
            view && wide
              ? "lg:grid-cols-[18rem_minmax(0,1fr)_minmax(24rem,40vw)] xl:grid-cols-[20rem_minmax(0,1fr)_minmax(28rem,42vw)]"
              : "lg:grid-cols-[18rem_minmax(0,1fr)] xl:grid-cols-[20rem_minmax(0,1fr)]",
          )}
        >
          <aside aria-label="Library" className="hidden min-h-0 overflow-y-auto p-4 lg:block">
            <LibraryPane {...library} onSelect={openPaper} />
          </aside>

          <main id="conversation" className="min-h-0 overflow-y-auto px-4 py-4 lg:px-6">
            {/* Switching topic starts the question box afresh: its @-mentions were the old one's. */}
            <ConversationPane key={switches} />
          </main>

          <SourceDrawer view={view} onClose={close} returnTo={returnTo} />
        </div>
      </div>

      {/* Narrow screens: the library as a drawer. */}
      <Sheet open={libraryOpen} onOpenChange={setLibraryOpen}>
        <SheetContent side="left" className="w-[min(22rem,90vw)] overflow-y-auto p-4">
          {/* One visible "Library" heading: the drawer's own title, which labels the drawer. */}
          <LibraryPane
            {...library}
            onSelect={(id) => {
              setLibraryOpen(false);
              openPaper(id);
            }}
            renderHeading={(id) => (
              <SheetTitle id={id} className="text-lg">
                Library
              </SheetTitle>
            )}
          />
          <SheetDescription className="sr-only">Your papers and the upload area</SheetDescription>
        </SheetContent>
      </Sheet>
    </div>
  );
}
