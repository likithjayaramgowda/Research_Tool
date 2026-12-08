"use client";

import Link from "next/link";
import { useState } from "react";

import { AccountMenu } from "@/components/auth/account-menu";
import { CitationStyleSelect } from "@/components/citation/citation-style-select";
import { LibraryProvider } from "@/components/library/library-provider";
import { ThemeToggle } from "@/components/theme/theme-toggle";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { draft } from "@/lib/copy";
import { ConversationPane } from "./conversation-pane";
import { ConversationProvider, useConversation } from "./conversation-provider";
import { LensProvider } from "./lens";
import { LibraryPane } from "./library-pane";
import { SourceSheet } from "./source-sheet";

interface AppShellProps {
  /**
   * "library": the signed-in user's own papers. "demo": the shared demo papers.
   * "sample": invented data, for /design/desk.
   */
  workspace: "library" | "demo" | "sample";
}

/** The source sheet, filled with the passages the answers so far cite. */
function Sources({ className, headerClassName }: { className?: string; headerClassName?: string }) {
  const { papers, passages } = useConversation();
  return (
    <SourceSheet
      papers={papers}
      passages={passages}
      className={className}
      headerClassName={headerClassName}
    />
  );
}

/**
 * The reading desk: Library on the left, Conversation in the middle, Source sheet on the right.
 * Below 1024px the library becomes a drawer and the source becomes a bottom sheet, which opens
 * by itself when a citation is chosen.
 */
export function AppShell({ workspace }: AppShellProps) {
  const own = workspace === "library";
  const sample = workspace === "sample";
  const [selectedPaper, setSelectedPaper] = useState<string | null>(sample ? "p1" : null);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [sourceOpen, setSourceOpen] = useState(false);

  // A click on any citation chip (mouse, or Enter on the keyboard) opens the source sheet when
  // the desk is too narrow to show it beside the conversation.
  const openSourceOnNarrow = (event: React.MouseEvent) => {
    if (!(event.target as HTMLElement).closest("[data-citation-chip]")) return;
    if (!window.matchMedia("(min-width: 1024px)").matches) setSourceOpen(true);
  };

  const desk = (
    <ConversationProvider scope={own ? "library" : "demo"} sample={sample}>
      <LensProvider>
        <div className="flex h-dvh flex-col">
          <header className="border-rule flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b px-4 py-3">
            <div className="flex items-baseline gap-3">
              <Link href="/" className="font-heading rounded-md text-lg font-semibold">
                LitLens
              </Link>
              {/* Answers and libraries are real on both desks; the cards and gaps tabs are still
                samples and say so themselves. */}
              {workspace === "demo" && (
                <span className="text-graphite text-xs">{draft("Demo library")}</span>
              )}
              {sample && <span className="text-graphite text-xs">{draft("Sample library")}</span>}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                className="lg:hidden"
                onClick={() => setLibraryOpen(true)}
              >
                Library
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="lg:hidden"
                onClick={() => setSourceOpen(true)}
              >
                Source
              </Button>
              <CitationStyleSelect />
              <ThemeToggle />
              <AccountMenu />
            </div>
          </header>

          <div className="grid min-h-0 flex-1 lg:grid-cols-[18rem_minmax(0,1fr)_24rem] xl:grid-cols-[20rem_minmax(0,1fr)_28rem]">
            <aside aria-label="Library" className="hidden min-h-0 overflow-y-auto p-4 lg:block">
              <LibraryPane
                demo={workspace === "demo"}
                selectedId={selectedPaper}
                onSelect={setSelectedPaper}
              />
            </aside>

            <main
              id="conversation"
              onClick={openSourceOnNarrow}
              className="min-h-0 overflow-y-auto px-4 py-4 lg:px-6"
            >
              <ConversationPane />
            </main>

            <aside aria-label="Source" className="hidden min-h-0 p-4 lg:flex lg:flex-col">
              <Sources className="h-full" />
            </aside>
          </div>
        </div>

        {/* Narrow screens: the library as a drawer... */}
        <Sheet open={libraryOpen} onOpenChange={setLibraryOpen}>
          <SheetContent side="left" className="w-[min(22rem,90vw)] overflow-y-auto p-4">
            {/* One visible "Library" heading: the drawer's own title, which labels the drawer. */}
            <LibraryPane
              demo={workspace === "demo"}
              selectedId={selectedPaper}
              onSelect={(id) => {
                setSelectedPaper(id);
                setLibraryOpen(false);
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

        {/* ...and the source as a bottom sheet. */}
        <Sheet open={sourceOpen} onOpenChange={setSourceOpen}>
          <SheetContent side="bottom" className="h-[75dvh] gap-0 p-0" showCloseButton>
            <SheetHeader className="sr-only">
              <SheetTitle>Source</SheetTitle>
              <SheetDescription>The passage your citation points to</SheetDescription>
            </SheetHeader>
            <Sources headerClassName="pr-14" className="h-full rounded-none" />
          </SheetContent>
        </Sheet>
      </LensProvider>
    </ConversationProvider>
  );
  return own ? <LibraryProvider>{desk}</LibraryProvider> : desk;
}
