"use client";

import { useCitationStyle } from "@/components/citation/citation-style-provider";
import { shortName } from "@/lib/citation";
import { draft } from "@/lib/copy";
import { listDemoPapers } from "@/lib/demo/library";
import { useDemoRead } from "./use-demo-read";

const LINK = "rounded-md underline underline-offset-2";

/** The shared demo's papers, each with what its CC BY licence asks us to show. */
export function DemoPapers({
  selectedId,
  onSelect,
}: {
  selectedId: string | null;
  onSelect: (paperId: string) => void;
}) {
  const { style } = useCitationStyle();
  const { data, failed } = useDemoRead(listDemoPapers);
  if (failed) {
    return (
      <p role="alert" className="text-alert text-sm">
        {draft("The demo papers could not be read. Reload the page to try again.")}
      </p>
    );
  }
  if (!data) {
    return (
      <p role="status" className="text-graphite text-sm">
        {draft("Opening the demo library")}
      </p>
    );
  }
  return (
    <>
      <ul className="sheet px-4 py-1">
        {data.map((paper) => (
          <li
            key={paper.id}
            data-testid="demo-paper"
            className="border-rule flex flex-col gap-1 border-b py-3 last:border-b-0"
          >
            <button
              type="button"
              data-opens-source=""
              onClick={() => onSelect(paper.id)}
              aria-current={paper.id === selectedId ? "true" : undefined}
              className="flex min-w-0 flex-col gap-1 rounded-md text-left hover:underline"
            >
              <span className="font-heading text-sm leading-snug font-semibold">{paper.title}</span>
              <span className="text-graphite text-xs">{shortName(paper, style)}</span>
            </button>
            {paper.attribution && (
              <span className="text-graphite flex gap-3 text-xs">
                <a className={LINK} href={paper.attribution.arxivUrl} rel="noreferrer">
                  arXiv<span className="sr-only">: {paper.title}</span>
                </a>
                <a className={LINK} href={paper.attribution.licenceUrl} rel="license noreferrer">
                  CC BY 4.0<span className="sr-only">: {paper.title}</span>
                </a>
              </span>
            )}
          </li>
        ))}
      </ul>
      <p className="text-graphite text-xs">
        {draft(
          "Shared under CC BY 4.0 by their authors. LitLens splits their text into passages, which answers quote and cite.",
        )}
      </p>
    </>
  );
}
