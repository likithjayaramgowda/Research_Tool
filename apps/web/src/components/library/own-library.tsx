"use client";

import { DemoLoop } from "@/components/litlens/demo-loop";
import { EmptyState } from "@/components/litlens/empty-state";
import { CheckPapersButton } from "@/components/relevance/relevance-label";
import { TopicBox } from "@/components/relevance/topic-box";
import { useTopics } from "@/components/topics/topics-provider";
import { Button } from "@/components/ui/button";
import { draft } from "@/lib/copy";
import { LibraryPaperRow } from "./library-paper-row";
import type { useLibrary } from "./library-provider";
import { UploadRow } from "./upload-row";

interface OwnLibraryProps {
  library: NonNullable<ReturnType<typeof useLibrary>>;
  selectedId: string | null;
  onSelect: (paperId: string) => void;
}

/** The visitor's own papers and the files on their way into them. */
export function OwnLibrary({ library, selectedId, onSelect }: OwnLibraryProps) {
  const { papers, loadFailed, uploads, reload, dismiss, remove } = library;
  const severalTopics = (useTopics()?.topics?.length ?? 0) > 1;
  // A paper this tab is still sending is shown by its upload row, not twice.
  const sending = new Set(uploads.map((upload) => upload.paperId));
  const stored = (papers ?? []).filter((paper) => !sending.has(paper.id));

  if (loadFailed) {
    return (
      <div className="sheet flex flex-col items-start gap-3 p-4">
        <p role="alert" className="text-alert text-sm">
          {draft("Your library could not be read.")}
        </p>
        <Button variant="outline" size="sm" onClick={() => void reload()}>
          {draft("Try again")}
        </Button>
      </div>
    );
  }
  if (papers === null) {
    return (
      <p role="status" className="sheet text-graphite p-4 text-sm">
        {draft("Opening your library")}
      </p>
    );
  }
  if (stored.length === 0 && uploads.length === 0) {
    // An empty topic beside others that have papers: no need to explain the product again.
    if (severalTopics) {
      return (
        <div className="sheet p-4" data-testid="empty-topic">
          <EmptyState
            title={draft("No papers in this topic yet.")}
            description={draft("Add a paper below. Questions here only search this topic.")}
          />
        </div>
      );
    }
    return (
      <div className="sheet flex flex-col gap-4 p-4">
        <DemoLoop variant="compact" />
        <EmptyState
          title={draft("No papers yet.")}
          description={draft("Add a paper below, then ask it a question.")}
        />
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <div className="sheet flex flex-col gap-3 p-4">
        <TopicBox />
        <CheckPapersButton />
      </div>
      <ul className="sheet px-4 py-1">
        {stored.map((paper) => (
          <LibraryPaperRow
            key={paper.id}
            paper={paper}
            selected={paper.id === selectedId}
            onSelect={onSelect}
            onDelete={remove}
            paused={library.pausedIds.has(paper.id)}
          />
        ))}
        {uploads.map((upload) => (
          <UploadRow key={upload.key} upload={upload} onDismiss={dismiss} />
        ))}
      </ul>
    </div>
  );
}
