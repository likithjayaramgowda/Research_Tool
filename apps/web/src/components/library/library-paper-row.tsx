"use client";

import { CircleAlertIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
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
import type { LibraryPaper, LibraryStatus } from "@/lib/uploads/papers";
import { formatSize } from "@/lib/uploads/validate";
import { cn } from "@/lib/utils";

const STATUS_TEXT: Record<LibraryStatus, string> = {
  uploading: draft("Upload not finished. Delete it and upload the file again."),
  uploaded: draft("Uploaded, waiting to be processed"),
  reading: draft("Reading"),
  ready: draft("Ready"),
  failed: draft("This file could not be read."),
};

interface LibraryPaperRowProps {
  paper: LibraryPaper;
  selected: boolean;
  onSelect: (paperId: string) => void;
  onDelete: (paperId: string) => Promise<void>;
}

/** One of the visitor's own papers, with a way to delete it. */
export function LibraryPaperRow({ paper, selected, onSelect, onDelete }: LibraryPaperRowProps) {
  const name = paper.title ?? paper.fileName;
  return (
    <li
      data-testid="library-paper"
      className={cn(
        "border-rule flex items-start gap-2 border-b py-3 last:border-b-0",
        selected && "bg-accent -mx-3 rounded-md px-3",
      )}
    >
      <button
        type="button"
        onClick={() => onSelect(paper.id)}
        aria-current={selected ? "true" : undefined}
        className="flex min-w-0 flex-1 flex-col gap-1 rounded-md text-left"
      >
        <span className="font-heading text-sm leading-snug font-semibold break-words">{name}</span>
        <span className="text-graphite text-xs">{formatSize(paper.size)}</span>
        <span
          className={cn(
            "mt-1 flex items-start gap-2 text-xs font-semibold",
            paper.status === "failed" && "text-alert",
          )}
        >
          {paper.status === "failed" && (
            <CircleAlertIcon className="text-alert size-4 shrink-0" aria-hidden />
          )}
          {STATUS_TEXT[paper.status]}
        </span>
      </button>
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
          <p className="font-heading text-sm font-semibold break-words">{name}</p>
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
