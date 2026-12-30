"use client";

import Link from "next/link";
import { useId } from "react";

import { useSession } from "@/components/auth/session-provider";
import { DemoPapers } from "@/components/demo/demo-papers";
import { FindPapersButton } from "@/components/find/find-papers";
import { useLibrary } from "@/components/library/library-provider";
import { OwnLibrary } from "@/components/library/own-library";
import { TopicManager } from "@/components/topics/topic-manager";
import { TopicSelect } from "@/components/topics/topic-select";
import { buttonVariants } from "@/components/ui/button";
import { LIBRARY_PATH, signInPathFor } from "@/lib/auth/paths";
import { papers as samplePapers } from "@/lib/fixtures";
import type { Paper } from "@/lib/types";
import { DemoLoop } from "./demo-loop";
import { EmptyState } from "./empty-state";
import { PaperRow } from "./paper-row";
import { UploadDropzone } from "./upload-dropzone";
import { draft } from "@/lib/copy";

interface LibraryPaneProps {
  /** Show the shared demo's real papers. */
  demo?: boolean;
  /** Sample papers to show where there is no real library (/design). */
  papers?: Paper[];
  selectedId: string | null;
  onSelect: (paperId: string) => void;
  /**
   * Supplies the pane's one heading, given the id the section is labelled by. The mobile drawer
   * passes its own title here so "Library" is shown once. Defaults to a plain h2.
   */
  renderHeading?: (id: string) => React.ReactNode;
}

/**
 * The left pane: the papers in the workspace, and a place to add more.
 *
 * In a signed-in user's workspace (inside a LibraryProvider) these are their own papers and
 * uploads work. In the demo they are the shared demo papers, elsewhere sample data, and in both
 * uploading is switched off: the demo is shared by everyone, so it is never somewhere to upload
 * to (D31).
 */
export function LibraryPane({
  demo = false,
  papers = samplePapers,
  selectedId,
  onSelect,
  renderHeading,
}: LibraryPaneProps) {
  const headingId = useId();
  const session = useSession();
  const library = useLibrary();
  const demoSession = session?.viewer.isAnonymous ?? false;
  // A signed-in user looking at the demo: uploads belong in their own library.
  const signedInElsewhere = !library && session !== null && !demoSession;
  return (
    <div className="flex flex-col gap-6">
      <section aria-labelledby={headingId} className="flex flex-col gap-3">
        {renderHeading ? (
          renderHeading(headingId)
        ) : (
          <h2 id={headingId} className="text-lg">
            Library
          </h2>
        )}
        <TopicSelect showLabel />
        <TopicManager />
        {library ? (
          <OwnLibrary library={library} selectedId={selectedId} onSelect={onSelect} />
        ) : demo ? (
          <DemoPapers selectedId={selectedId} onSelect={onSelect} />
        ) : papers.length === 0 ? (
          <div className="sheet flex flex-col gap-4 p-4">
            <DemoLoop variant="compact" />
            <EmptyState
              title={draft("No papers yet.")}
              description={draft("Add a paper below, then ask it a question.")}
            />
          </div>
        ) : (
          <ul className="sheet px-4 py-1">
            {papers.map((paper) => (
              <PaperRow
                key={paper.id}
                paper={paper}
                selected={paper.id === selectedId}
                onSelect={onSelect}
              />
            ))}
          </ul>
        )}
      </section>
      {(library || demoSession) && <FindPapersButton />}
      <UploadDropzone
        // D8: uploading needs a Google account. A demo session sees the upload area, so it is
        // clear the feature exists, but it is switched off with the reason and the way in.
        onFiles={library?.add}
        disabled={demoSession || signedInElsewhere}
        gate={demoSession ? <UploadGate /> : signedInElsewhere ? <LibraryLink /> : undefined}
      />
    </div>
  );
}

/** In place of "Choose files" for a demo session: why, and how to get uploads. */
function UploadGate() {
  return (
    <div className="flex flex-col items-start gap-3" data-testid="upload-gate">
      <p className="text-sm">
        {draft(
          "Uploading needs a Google account, so your papers stay in a private library only you can read. Sign in to add your own; this demo session comes with you.",
        )}
      </p>
      <Link href={signInPathFor(LIBRARY_PATH)} className={buttonVariants({ variant: "outline" })}>
        Sign in with Google
      </Link>
    </div>
  );
}

/** In place of "Choose files" on the demo for a signed-in user. */
function LibraryLink() {
  return (
    <div className="flex flex-col items-start gap-3" data-testid="upload-elsewhere">
      <p className="text-sm">
        {draft("The demo library is shared by everyone, so nothing is uploaded here.")}
      </p>
      <Link href={LIBRARY_PATH} className={buttonVariants({ variant: "outline" })}>
        {draft("Go to your library")}
      </Link>
    </div>
  );
}
