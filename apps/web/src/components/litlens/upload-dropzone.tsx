"use client";

import { useId, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { draft } from "@/lib/copy";

interface UploadDropzoneProps {
  /** Called with whatever was chosen or dropped, so a file that is refused can say why. */
  onFiles?: (files: File[]) => void;
  /** Shows an error message in the alert colour. */
  error?: string;
  disabled?: boolean;
  /** Why uploading is unavailable, shown in place of the button (e.g. for demo sessions). */
  gate?: React.ReactNode;
  className?: string;
}

/** Drag PDFs onto it, or press the button. Without `onFiles` it is only a picture of one. */
export function UploadDropzone({
  onFiles,
  error,
  disabled = false,
  gate,
  className,
}: UploadDropzoneProps) {
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const hintId = useId();

  const handle = (list: FileList | null) => {
    if (!list || disabled) return;
    onFiles?.(Array.from(list));
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        handle(e.dataTransfer.files);
      }}
      className={cn(
        "border-input flex flex-col items-start gap-3 rounded-lg border-2 border-dashed p-5 transition-colors",
        dragging && "border-ink bg-accent border-solid",
        error && "border-alert",
        disabled && "border-rule",
        className,
      )}
    >
      <p className="font-heading text-base font-semibold">Drop PDF files here</p>
      {/* The numbers are R4 and D9 and must stay right. */}
      <div id={hintId} className="text-graphite flex flex-col gap-1 text-sm">
        <p>{draft("PDFs only. Up to 30 papers and 50 MB in all, 20 MB per file.")}</p>
        <p>{draft("Accounts inactive for 30 days lose their papers, questions and answers.")}</p>
      </div>
      <input
        ref={input}
        type="file"
        accept="application/pdf"
        multiple
        hidden
        disabled={disabled}
        aria-describedby={hintId}
        onChange={(e) => {
          handle(e.target.files);
          e.target.value = "";
        }}
      />
      {gate ?? (
        <Button variant="outline" disabled={disabled} onClick={() => input.current?.click()}>
          Choose files
        </Button>
      )}
      {error && (
        <p role="alert" className="text-alert text-sm">
          {error}
        </p>
      )}
    </div>
  );
}
