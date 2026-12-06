"use client";

import { CircleAlertIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { draft } from "@/lib/copy";
import { uploadMessage } from "@/lib/uploads/messages";
import { FileName } from "./file-name";
import type { Upload } from "./library-provider";

/** A file on its way: waiting its turn, sending (with bytes sent), or refused and why. */
export function UploadRow({
  upload,
  onDismiss,
}: {
  upload: Upload;
  onDismiss: (key: string) => void;
}) {
  return (
    <li
      data-testid="upload"
      className="border-rule flex flex-col gap-1 border-b py-3 last:border-b-0"
    >
      <FileName
        name={upload.name}
        clamp
        className="font-heading text-sm leading-snug font-semibold"
      />
      {upload.state === "waiting" && (
        <span className="text-graphite text-xs">{draft("Waiting to upload")}</span>
      )}
      {upload.state === "sending" && (
        <>
          <span className="text-xs font-semibold">
            {draft("Uploading")} {upload.percent}%
          </span>
          <Progress
            value={upload.percent}
            aria-label={`${draft("Uploading")} ${upload.name}`}
            className="w-full"
          />
        </>
      )}
      {upload.state === "failed" && upload.error && (
        <div className="flex items-start gap-2">
          <CircleAlertIcon className="text-alert size-4 shrink-0" aria-hidden />
          <p role="alert" className="text-alert min-w-0 flex-1 text-xs">
            {uploadMessage(upload.error)}
          </p>
          <Button variant="outline" size="sm" onClick={() => onDismiss(upload.key)}>
            {draft("Dismiss")}
          </Button>
        </div>
      )}
    </li>
  );
}
