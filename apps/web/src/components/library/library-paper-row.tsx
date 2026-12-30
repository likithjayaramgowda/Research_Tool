"use client";

import { CheckIcon, CircleAlertIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";

import { SimilarPapersButton } from "@/components/find/find-papers";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { draft } from "@/lib/copy";
import { toUploadError } from "@/lib/uploads/api";
import { type UploadErrorCode, uploadMessage } from "@/lib/uploads/messages";
import type { LibraryPaper } from "@/lib/uploads/papers";
import {
  failureReason,
  isBeingProcessed,
  PAUSED_TEXT,
  STATUS_TEXT,
} from "@/lib/uploads/processing";
import { formatSize } from "@/lib/uploads/validate";
import { cn } from "@/lib/utils";
import { FileName } from "./file-name";

interface LibraryPaperRowProps {
  paper: LibraryPaper;
  selected: boolean;
  onSelect: (paperId: string) => void;
  onDelete: (paperId: string) => Promise<void>;
  /** The worker's host refused to start when this was sent: the paper is waiting for next month. */
  paused?: boolean;
}

/** One of the visitor's own papers, with a way to delete it. */
export function LibraryPaperRow({
  paper,
  selected,
  onSelect,
  onDelete,
  paused = false,
}: LibraryPaperRowProps) {
  const name = paper.title ?? paper.fileName;
  const processing = isBeingProcessed(paper.status);
  const status = paused && paper.status === "uploaded" ? PAUSED_TEXT : STATUS_TEXT[paper.status];
  return (
    <li
      data-testid="library-paper"
      data-status={paper.status}
      className={cn(
        "border-rule flex items-start gap-2 border-b py-3 last:border-b-0",
        selected && "bg-accent -mx-3 rounded-md px-3",
      )}
    >
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <button
          type="button"
          data-opens-source=""
          // Until the file has arrived there is nothing to open.
          disabled={paper.status === "uploading"}
          onClick={() => onSelect(paper.id)}
          aria-current={selected ? "true" : undefined}
          className="flex w-full min-w-0 flex-col gap-1 rounded-md text-left"
        >
          <FileName name={name} clamp className="font-heading text-sm leading-snug font-semibold" />
          <span className="text-graphite text-xs">{formatSize(paper.size)}</span>
          <span
            className={cn(
              "mt-1 flex items-start gap-2 text-xs font-semibold",
              paper.status === "failed" && "text-alert",
            )}
          >
            {paper.status === "ready" && (
              <CheckIcon className="text-graphite size-4 shrink-0" aria-hidden />
            )}
            {paper.status === "failed" && (
              <CircleAlertIcon className="text-alert size-4 shrink-0" aria-hidden />
            )}
            {paper.status === "failed" ? failureReason(paper.error) : status}
            {processing && <span className="text-graphite tabular-nums">{paper.progress}%</span>}
          </span>
        </button>
        {processing && (
          // The bar jumps to each new value: nothing moves by itself on a reading surface (D19).
          <Progress
            value={paper.progress}
            aria-label={`${status}: ${name}`}
            className="w-full **:data-[slot=progress-indicator]:transition-none"
          />
        )}
        {paper.status === "ready" && <SimilarPapersButton paperId={paper.id} name={name} />}
      </div>
      <DeleteButton name={name} onDelete={() => onDelete(paper.id)} />
    </li>
  );
}

/** The bin button and the question it asks before anything is deleted. */
function DeleteButton({ name, onDelete }: { name: string; onDelete: () => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<UploadErrorCode | null>(null);

  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onDelete(); // on success the row, and this dialog with it, goes away
    } catch (failure) {
      setError(toUploadError(failure).code);
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={`${draft("Delete")} ${name}`}
        onClick={() => {
          setError(null);
          setOpen(true);
        }}
      >
        <Trash2Icon aria-hidden />
      </Button>
      <Dialog open={open} onOpenChange={(next) => !busy && setOpen(next)}>
        <DialogContent showCloseButton={false}>
          <DialogHeader>
            <DialogTitle>{draft("Delete this paper?")}</DialogTitle>
            <DialogDescription>{draft("This can't be undone.")}</DialogDescription>
          </DialogHeader>
          <FileName name={name} className="font-heading text-sm font-semibold" />
          {error && (
            <p role="alert" className="text-alert text-sm">
              {uploadMessage(error)}
            </p>
          )}
          <DialogFooter>
            <DialogClose render={<Button variant="outline" disabled={busy} />}>
              {draft("Cancel")}
            </DialogClose>
            <Button disabled={busy} onClick={() => void confirm()}>
              {busy ? draft("Deleting") : draft("Delete")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
