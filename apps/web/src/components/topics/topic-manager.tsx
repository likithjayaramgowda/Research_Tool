"use client";

import { useId, useState } from "react";

import { useLibrary } from "@/components/library/library-provider";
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
import { Input } from "@/components/ui/input";
import { draft } from "@/lib/copy";
import {
  cleanTopicName,
  MAX_TOPIC_NAME,
  MAX_TOPICS,
  TopicError,
  type TopicErrorCode,
  topicMessage,
} from "@/lib/topics";
import { useTopics } from "./topics-provider";

type Open = "new" | "rename" | "delete" | null;

const codeOf = (failure: unknown): TopicErrorCode =>
  failure instanceof TopicError ? failure.code : "failed";

/** New, rename and delete, for the student's own topics. */
export function TopicManager() {
  const context = useTopics();
  const library = useLibrary();
  const [open, setOpen] = useState<Open>(null);
  const [failure, setFailure] = useState<TopicErrorCode | null>(null);
  const [busy, setBusy] = useState(false);
  const reason = useId();
  if (context?.kind !== "own" || !context.topics || !context.current || !library) return null;
  const { topics, current } = context;
  const full = topics.length >= MAX_TOPICS;
  const only = topics.length === 1;
  const papers =
    (library.allPapers?.filter((p) => p.topicId === current.id).length ?? 0) +
    library.uploads.filter((u) => u.state !== "failed" && u.paperId === null).length;

  const show = (next: Open) => {
    setFailure(null);
    setOpen(next);
  };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setFailure(null);
    try {
      await work();
      setOpen(null);
    } catch (error) {
      setFailure(codeOf(error));
    } finally {
      setBusy(false);
    }
  };

  const remove = () =>
    run(async () => {
      await context.remove(current.id);
      // The rows went with the topic; this removes their files.
      await library.tidy();
    });

  return (
    <div className="flex flex-col items-start gap-2">
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={full}
          aria-describedby={full ? reason : undefined}
          onClick={() => show("new")}
        >
          {draft("New topic")}
        </Button>
        <Button variant="ghost" size="sm" onClick={() => show("rename")}>
          {draft("Rename topic")}
        </Button>
        {!only && (
          <Button
            variant="ghost"
            size="sm"
            // Until the papers have been read there is no telling whether any would be lost.
            disabled={busy || !library.allPapers}
            // Asks first only when there is something to lose.
            onClick={() => (papers > 0 ? show("delete") : void remove())}
          >
            {draft("Delete topic")}
          </Button>
        )}
      </div>
      {full && (
        <p id={reason} className="text-graphite text-xs">
          {topicMessage("limit")}
        </p>
      )}
      {failure && open === null && (
        <p role="alert" className="text-alert text-sm">
          {topicMessage(failure)}
        </p>
      )}

      <NameDialog
        open={open === "new"}
        title={draft("New topic")}
        action={draft("Create")}
        initial=""
        busy={busy}
        failure={failure}
        onClose={() => show(null)}
        onSave={(name) => run(() => context.create(name))}
      />
      <NameDialog
        open={open === "rename"}
        title={draft("Rename topic")}
        action={draft("Save")}
        initial={current.name}
        busy={busy}
        failure={failure}
        onClose={() => show(null)}
        onSave={(name) => run(() => context.rename(current.id, name))}
      />

      <Dialog open={open === "delete"} onOpenChange={(next) => !next && !busy && show(null)}>
        <DialogContent showCloseButton={false}>
          <DialogHeader>
            <DialogTitle>{draft("Delete this topic?")}</DialogTitle>
            <DialogDescription>
              {papers === 1
                ? draft(
                    "Its 1 paper and any saved questions are deleted too. This can't be undone.",
                  )
                : draft(
                    `Its ${papers} papers and any saved questions are deleted too. This can't be undone.`,
                  )}
            </DialogDescription>
          </DialogHeader>
          <p className="font-heading text-sm font-semibold break-words">{current.name}</p>
          {failure && (
            <p role="alert" className="text-alert text-sm">
              {topicMessage(failure)}
            </p>
          )}
          <DialogFooter>
            <DialogClose render={<Button variant="outline" disabled={busy} />}>
              {draft("Cancel")}
            </DialogClose>
            <Button disabled={busy} onClick={() => void remove()}>
              {busy ? draft("Deleting") : draft("Delete topic")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function NameDialog({
  open,
  title,
  action,
  initial,
  busy,
  failure,
  onClose,
  onSave,
}: {
  open: boolean;
  title: string;
  action: string;
  initial: string;
  busy: boolean;
  failure: TopicErrorCode | null;
  onClose: () => void;
  onSave: (name: string) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && !busy && onClose()}>
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {draft("Questions search only the papers in the topic you have chosen.")}
          </DialogDescription>
        </DialogHeader>
        {/* Mounted each time the dialog opens, so it starts from the current name. */}
        <NameForm initial={initial} busy={busy} action={action} onSave={onSave} />
        {failure && (
          <p role="alert" className="text-alert text-sm">
            {topicMessage(failure)}
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}

function NameForm({
  initial,
  busy,
  action,
  onSave,
}: {
  initial: string;
  busy: boolean;
  action: string;
  onSave: (name: string) => void;
}) {
  const [text, setText] = useState(initial);
  const id = useId();
  const name = cleanTopicName(text);
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (name && !busy) onSave(name);
      }}
    >
      <div className="flex flex-col gap-2">
        <label htmlFor={id} className="text-sm font-semibold">
          {draft("Topic name")}
        </label>
        <Input
          id={id}
          value={text}
          maxLength={MAX_TOPIC_NAME}
          onChange={(event) => setText(event.target.value)}
          autoComplete="off"
        />
      </div>
      <DialogFooter>
        <DialogClose render={<Button type="button" variant="outline" disabled={busy} />}>
          {draft("Cancel")}
        </DialogClose>
        <Button type="submit" disabled={busy || !name}>
          {action}
        </Button>
      </DialogFooter>
    </form>
  );
}
