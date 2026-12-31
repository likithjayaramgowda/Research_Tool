"use client";

import { ExternalLinkIcon, LoaderCircleIcon, SearchIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { useLibrary } from "@/components/library/library-provider";
import { useTopics } from "@/components/topics/topics-provider";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { LIBRARY_PATH, signInPathFor } from "@/lib/auth/paths";
import { draft } from "@/lib/copy";
import {
  type FindApi,
  type Found,
  type FoundPaper,
  findApi,
  findMessage,
  licenceLabel,
  SOURCE_LABEL,
  toFindError,
} from "@/lib/find/api";
import { browserClient } from "@/lib/supabase/client";

async function accessToken(): Promise<string | null> {
  const { data } = await browserClient().auth.getSession();
  return data.session?.access_token ?? null;
}

const api: FindApi = findApi(accessToken);

type Check = { kind: "checking" } | { kind: "yes"; licence: string | null } | { kind: "no" };

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; found: Found }
  | { kind: "failed"; message: string };

/** What a search is about: words typed in, or a paper already in the library. */
export type FindTarget = { kind: "words" } | { kind: "similar"; paperId: string; name: string };

interface FindPapersDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  target: FindTarget;
  /** "Similar papers" found OpenAlex does not know the paper (or its budget is spent). */
  onSimilarUnavailable?: () => void;
}

/** The attribution each source's terms ask for, shown with the answer that came from it. */
function Attribution({ found }: { found: Found }) {
  const by = found.answeredBy;
  return (
    <p className="text-graphite text-xs" data-testid="find-attribution">
      {by === "arxiv"
        ? draft("Thank you to arXiv for use of its open access interoperability.")
        : draft("Results from OpenAlex.")}
    </p>
  );
}

function ResultCard({
  paper,
  canAddHere,
  check,
  added,
  busy,
  error,
  onAdd,
}: {
  paper: FoundPaper;
  /** The state of arXiv's licence check, for a paper on arXiv. */
  check: Check | undefined;
  /** False for a demo session: it can search but not add. */
  canAddHere: boolean;
  added: boolean;
  busy: boolean;
  error: string | null;
  onAdd: () => void;
}) {
  const byline = [
    paper.authors.slice(0, 4).join(", ") + (paper.authors.length > 4 ? ", et al." : ""),
    paper.year,
    paper.venue,
  ]
    .filter((part) => part !== "" && part !== null)
    .join(" · ");
  const confirmed = paper.checkLicence && check?.kind === "yes";
  const canAdd = paper.canAdd || confirmed;
  const checking = paper.checkLicence && (check === undefined || check.kind === "checking");
  const licence = licenceLabel(confirmed ? check.licence : paper.licence);
  const title = paper.title ?? draft("Untitled");
  return (
    <li
      className="border-rule flex flex-col gap-2 border-b py-4 last:border-b-0"
      data-testid="find-result"
    >
      <h3 className="font-heading text-sm leading-snug font-semibold">{title}</h3>
      {byline && <p className="text-graphite text-xs">{byline}</p>}
      {paper.abstract && <p className="line-clamp-3 text-sm">{paper.abstract}</p>}
      <div className="flex flex-wrap items-center gap-2">
        {paper.inTopic || added ? (
          <span className="text-sm font-semibold" data-testid="find-in-topic">
            {added ? draft("Added. It is being processed.") : draft("Already in this topic")}
          </span>
        ) : canAdd && canAddHere ? (
          <Button size="sm" onClick={onAdd} disabled={busy} data-testid="find-add">
            {busy && <LoaderCircleIcon className="animate-spin" aria-hidden />}
            {busy ? draft("Adding") : draft("Add to this topic")}
          </Button>
        ) : canAdd ? (
          <span className="text-graphite text-xs" data-testid="find-add-needs-account">
            {draft("Adding a paper needs a Google account.")}{" "}
            <Link className="underline" href={signInPathFor(LIBRARY_PATH)}>
              {draft("Sign in")}
            </Link>
          </span>
        ) : checking && canAddHere ? (
          <span className="text-graphite text-xs" role="status" data-testid="find-checking">
            {draft("Checking the licence with arXiv")}
          </span>
        ) : null}
        {paper.sourceLink && (
          <a
            href={paper.sourceLink}
            target="_blank"
            rel="noopener noreferrer"
            className={buttonVariants({ variant: "outline", size: "sm" })}
            data-testid="find-open-source"
          >
            {draft("Open at source")}
            <ExternalLinkIcon aria-hidden />
          </a>
        )}
        {licence && <span className="text-graphite text-xs">{licence}</span>}
        {paper.foundAt.length > 0 && (
          <span className="text-graphite text-xs">
            {paper.foundAt.map((name) => SOURCE_LABEL[name]).join(", ")}
          </span>
        )}
      </div>
      {!canAdd && !checking && !paper.inTopic && (
        <p className="text-graphite text-xs" data-testid="find-cannot-add">
          {draft(
            "LitLens can only keep papers with an open licence. You can download this one at its source and upload it yourself.",
          )}
        </p>
      )}
      {error && (
        <p role="alert" className="text-alert text-sm">
          {error}
        </p>
      )}
    </li>
  );
}

export function FindPapersDialog({
  open,
  onOpenChange,
  target,
  onSimilarUnavailable,
}: FindPapersDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        {/* Mounted only while open, so every opening starts from a clean state. */}
        <FindBody target={target} onSimilarUnavailable={onSimilarUnavailable} />
      </DialogContent>
    </Dialog>
  );
}

function FindBody({
  target,
  onSimilarUnavailable,
}: {
  target: FindTarget;
  onSimilarUnavailable?: () => void;
}) {
  const session = useSession();
  const topics = useTopics();
  const library = useLibrary();
  const topicId = topics?.current?.id;
  const demoSession = session?.viewer.isAnonymous ?? false;
  const similarId = target.kind === "similar" ? target.paperId : null;
  const [query, setQuery] = useState("");
  // On from the start: the point of the dialog is to add papers, so show those first.
  const [onlyOpen, setOnlyOpen] = useState(true);
  const [state, setState] = useState<State>(similarId ? { kind: "loading" } : { kind: "idle" });
  const [added, setAdded] = useState<ReadonlySet<string>>(new Set());
  const [adding, setAdding] = useState<string | null>(null);
  const [addErrors, setAddErrors] = useState<Record<string, string>>({});
  const [checks, setChecks] = useState<Record<string, Check>>({});
  const latest = useRef(0);

  const settle = (mine: number, call: () => Promise<Found>) =>
    call().then(
      (found) => {
        if (mine === latest.current) setState({ kind: "done", found });
      },
      (failure: unknown) => {
        if (mine === latest.current) {
          setState({ kind: "failed", message: findMessage(toFindError(failure).code) });
        }
      },
    );

  const search = () => {
    setState({ kind: "loading" });
    void settle(++latest.current, () => api.search(query, topicId, onlyOpen));
  };

  // "Similar papers" searches at once, when the dialog opens.
  useEffect(() => {
    if (!similarId) return;
    let live = true;
    api.similar(similarId).then(
      (found) => live && setState({ kind: "done", found }),
      (failure: unknown) => {
        if (!live) return;
        const code = toFindError(failure).code;
        if (code === "similar_unavailable") onSimilarUnavailable?.();
        setState({ kind: "failed", message: findMessage(code) });
      },
    );
    return () => {
      live = false;
    };
    // The callback only hides the button; it does not change what is searched.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [similarId]);

  // Papers on arXiv are checked against arXiv's own record, one at a time (it allows one request
  // every few seconds for the whole site). A paper that cannot be checked is only opened at its
  // source. A demo session cannot add, so it asks for nothing.
  const found = state.kind === "done" ? state.found : null;
  useEffect(() => {
    if (!found || demoSession) return;
    let live = true;
    const wanted = found.results.filter((p) => p.checkLicence && p.arxivId).slice(0, 8);
    void (async () => {
      for (const paper of wanted) {
        if (!live || !paper.arxivId) return;
        setChecks((now) => ({ ...now, [paper.id]: { kind: "checking" } }));
        let outcome: Check = { kind: "no" };
        try {
          const answer = await api.checkLicence(paper.arxivId);
          if (answer.canAdd) outcome = { kind: "yes", licence: answer.licence };
        } catch {
          // Not checked: the paper stays "Open at source".
        }
        if (live) setChecks((now) => ({ ...now, [paper.id]: outcome }));
      }
    })();
    return () => {
      live = false;
    };
  }, [found, demoSession]);

  const add = async (paper: FoundPaper) => {
    setAdding(paper.id);
    setAddErrors((now) =>
      Object.fromEntries(Object.entries(now).filter(([id]) => id !== paper.id)),
    );
    try {
      await api.add(paper.id, topicId);
      setAdded((now) => new Set(now).add(paper.id));
      void library?.reload();
    } catch (failure) {
      const message = findMessage(toFindError(failure).code);
      setAddErrors((now) => ({ ...now, [paper.id]: message }));
    } finally {
      setAdding(null);
    }
  };

  const words = target.kind === "words";
  const heading =
    target.kind === "words" ? draft("Find papers") : `${draft("Papers similar to")} ${target.name}`;
  const results = state.kind === "done" ? state.found.results : [];
  return (
    <>
      <DialogHeader>
        <DialogTitle>{heading}</DialogTitle>
        <DialogDescription>
          {draft(
            "Search open sources for papers to read. Results are never used to answer your questions: a paper only counts once it is in your library.",
          )}
        </DialogDescription>
      </DialogHeader>
      {words && (
        <form
          className="flex gap-2"
          role="search"
          onSubmit={(event) => {
            event.preventDefault();
            if (query.trim().length > 0) search();
          }}
        >
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            aria-label={draft("What are you looking for?")}
            placeholder={draft("A subject, a method or a title")}
            maxLength={200}
            data-testid="find-input"
          />
          <Button type="submit" disabled={state.kind === "loading"} data-testid="find-submit">
            <SearchIcon aria-hidden />
            {draft("Search")}
          </Button>
        </form>
      )}
      {words && (
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={onlyOpen}
            onChange={(event) => setOnlyOpen(event.target.checked)}
            data-testid="find-only-open"
          />
          {draft("Only papers I can add here")}
        </label>
      )}
      <div aria-live="polite" className="flex flex-col gap-2">
        {state.kind === "loading" && (
          <p role="status" className="text-graphite text-sm" data-testid="find-loading">
            {draft("Searching")}
          </p>
        )}
        {state.kind === "failed" && (
          <p role="alert" className="text-alert text-sm" data-testid="find-failed">
            {state.message}
          </p>
        )}
        {state.kind === "done" && (
          <>
            {state.found.fellBack && (
              <p className="text-graphite text-xs" data-testid="find-fell-back">
                {draft(
                  "OpenAlex did not answer, so these results are from arXiv, which has no licence information. Papers can be opened at their source.",
                )}
              </p>
            )}
            {results.length === 0 ? (
              <p className="text-sm" data-testid="find-empty">
                {draft("No papers found. Try other words.")}
              </p>
            ) : (
              <ul className="flex flex-col" data-testid="find-results">
                {results.map((paper) => (
                  <ResultCard
                    key={paper.id + (paper.title ?? "")}
                    paper={paper}
                    canAddHere={!demoSession}
                    check={checks[paper.id]}
                    added={added.has(paper.id)}
                    busy={adding === paper.id}
                    error={addErrors[paper.id] ?? null}
                    onAdd={() => void add(paper)}
                  />
                ))}
              </ul>
            )}
            <Attribution found={state.found} />
          </>
        )}
      </div>
    </>
  );
}

/** "Find papers": opens the search. Demo sessions may search; adding needs a Google account. */
export function FindPapersButton() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)} data-testid="find-papers-open">
        <SearchIcon aria-hidden />
        {draft("Find papers")}
      </Button>
      <FindPapersDialog open={open} onOpenChange={setOpen} target={{ kind: "words" }} />
    </>
  );
}

/** Papers OpenAlex turned out not to know (or could not search for, its daily budget being spent)
 * this visit: their button stays hidden, so nobody is offered a button that cannot work. */
const noSimilar = new Set<string>();

/** "Similar papers" on one library paper. A demo visitor never sees it, and it goes away for a
 * paper OpenAlex does not know once the message about it is closed. */
export function SimilarPapersButton({ paperId, name }: { paperId: string; name: string }) {
  const session = useSession();
  const [open, setOpen] = useState(false);
  const [, hide] = useState(0);
  if (session?.viewer.isAnonymous !== false) return null;
  if (noSimilar.has(paperId) && !open) return null;
  return (
    <>
      <Button
        variant="ghost"
        size="xs"
        onClick={() => setOpen(true)}
        data-testid="similar-papers-open"
      >
        {draft("Similar papers")}
      </Button>
      <FindPapersDialog
        open={open}
        onOpenChange={setOpen}
        target={{ kind: "similar", paperId, name }}
        onSimilarUnavailable={() => {
          noSimilar.add(paperId);
          hide((n) => n + 1);
        }}
      />
    </>
  );
}
