"use client";

import type { PDFDocumentProxy } from "pdfjs-dist/legacy/build/pdf.mjs";
import { ChevronLeftIcon, ChevronRightIcon, ZoomInIcon, ZoomOutIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { useSession } from "@/components/auth/session-provider";
import { Button } from "@/components/ui/button";
import { draft } from "@/lib/copy";
import { type Located, type PageText, type Rect, locatePassage } from "@/lib/pdf/highlight";
import { type RawItem, textItems } from "@/lib/pdf/items";
import { loadPdfjs } from "@/lib/pdf/pdfjs";
import { SourceError, fileCache, readBoxes, readPaperFile } from "@/lib/pdf/source";
import { browserClient } from "@/lib/supabase/client";

/** A cited passage to find and highlight. */
export interface CitedPassage {
  id: string;
  text: string;
  page: number;
  pageEnd?: number;
}

interface PdfViewerProps {
  paperId: string;
  /** Absent when a paper is simply opened from the library. */
  passage?: CitedPassage;
  /** Told once the search for the passage has finished: false means nothing is highlighted. */
  onHighlight?: (found: boolean) => void;
}

const ZOOMS = [1, 1.5, 2, 3];

const files = fileCache((paperId) => readPaperFile(browserClient(), paperId));

async function pageText(doc: PDFDocumentProxy, page: number): Promise<PageText> {
  const loaded = await doc.getPage(page);
  const content = await loaded.getTextContent();
  return { page, items: textItems(content.items as RawItem[], loaded.getViewport({ scale: 1 })) };
}

/**
 * One page of a paper at a time, fitted to the panel's width, with the cited passage painted in
 * the highlighter. The page stays white in dark mode, as paper does, and the highlight is
 * multiplied onto it, so the words stay black and the yellow stays the one true yellow (D27).
 */
export default function PdfViewer({ paperId, passage, onHighlight }: PdfViewerProps) {
  const viewer = useSession()?.viewer.userId ?? "";
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [title, setTitle] = useState("");
  const [problem, setProblem] = useState<SourceError["code"] | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    let destroy: (() => Promise<void>) | undefined;
    void (async () => {
      try {
        const [file, { open }] = await Promise.all([files(viewer, paperId), loadPdfjs()]);
        if (!live) return;
        // PDF.js takes the bytes for itself, so it gets a copy of the cached ones.
        const task = open(file.data.slice());
        destroy = () => task.destroy();
        const opened = await task.promise;
        if (!live) return;
        setTitle(file.title);
        setDoc(opened);
      } catch (error) {
        if (live) setProblem(error instanceof SourceError ? error.code : "unavailable");
      }
    })();
    return () => {
      live = false;
      void destroy?.();
    };
  }, [viewer, paperId, attempt]);

  useEffect(() => {
    if (problem) onHighlight?.(false);
  }, [problem, onHighlight]);

  if (problem) {
    return (
      <div className="flex flex-col items-start gap-3 p-4" data-testid="pdf-problem">
        <p role="alert" className="text-alert text-sm">
          {problem === "not_found"
            ? draft("This paper's file could not be found.")
            : draft("The PDF could not be shown.")}
        </p>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            setProblem(null);
            setDoc(null);
            setAttempt((n) => n + 1);
          }}
        >
          {draft("Try again")}
        </Button>
      </div>
    );
  }
  if (!doc) {
    return (
      <p role="status" className="text-graphite p-4 text-sm">
        {draft("Opening the PDF")}
      </p>
    );
  }
  return (
    <Pages
      key={passage?.id ?? ""}
      doc={doc}
      title={title}
      passage={passage}
      onHighlight={onHighlight}
    />
  );
}

/** The page shown, its highlight, and the controls. Starts again for each passage. */
function Pages({
  doc,
  title,
  passage,
  onHighlight,
}: {
  doc: PDFDocumentProxy;
  title: string;
  passage?: CitedPassage;
  onHighlight?: (found: boolean) => void;
}) {
  const first = Math.min(Math.max(passage?.page ?? 1, 1), doc.numPages);
  const [page, setPage] = useState(first);
  const [zoom, setZoom] = useState(0);
  const [located, setLocated] = useState<Located | null>(null);
  const [width, setWidth] = useState(0);
  const [drawn, setDrawn] = useState<{ page: number; ratio: number; text: string } | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!passage) return;
    let live = true;
    const last = Math.min(passage.pageEnd ?? passage.page, doc.numPages);
    const numbers = Array.from({ length: Math.max(last - first + 1, 1) }, (_, i) => first + i);
    void Promise.all([
      Promise.all(numbers.map((n) => pageText(doc, n))),
      readBoxes(browserClient(), passage.id),
    ])
      .then(([pages, boxes]) => locatePassage(passage.text, pages, boxes))
      .catch((): Located => ({ method: "none", rects: new Map() }))
      .then((result) => {
        if (!live) return;
        setLocated(result);
        onHighlight?.(result.method !== "none");
      });
    return () => {
      live = false;
    };
  }, [doc, passage, first, onHighlight]);

  useEffect(() => {
    const box = scroller.current;
    if (!box) return;
    const observer = new ResizeObserver(() => setWidth(box.clientWidth));
    observer.observe(box);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!width || !canvas.current) return;
    let live = true;
    let cancel: (() => void) | undefined;
    const target = canvas.current;
    void (async () => {
      const loaded = await doc.getPage(page);
      if (!live) return;
      const natural = loaded.getViewport({ scale: 1 });
      const shown = width * ZOOMS[zoom];
      const density = Math.min(window.devicePixelRatio || 1, 2);
      const viewport = loaded.getViewport({ scale: (shown / natural.width) * density });
      // Drawn off screen first, so the old page stays until the new one is complete.
      const buffer = document.createElement("canvas");
      buffer.width = Math.floor(viewport.width);
      buffer.height = Math.floor(viewport.height);
      const task = loaded.render({ canvas: buffer, viewport });
      cancel = () => task.cancel();
      await task.promise;
      const content = await loaded.getTextContent();
      if (!live) return;
      target.width = buffer.width;
      target.height = buffer.height;
      target.getContext("2d")?.drawImage(buffer, 0, 0);
      const text = content.items.map((item) => ("str" in item ? item.str : "")).join(" ");
      setDrawn({ page, ratio: natural.height / natural.width, text });
    })().catch(() => {}); // cancelled by the next render
    return () => {
      live = false;
      cancel?.();
    };
  }, [doc, page, width, zoom]);

  const rects: Rect[] = useMemo(
    () => (drawn?.page === page ? (located?.rects.get(page) ?? []) : []),
    [located, drawn, page],
  );

  // Bring the highlight into view, without moving anything but this panel.
  useEffect(() => {
    const box = scroller.current;
    if (!box || rects.length === 0) return;
    const height = canvas.current?.getBoundingClientRect().height ?? 0;
    const top = Math.min(...rects.map((r) => r.y0));
    box.scrollTop = Math.max(0, top * height - box.clientHeight / 4);
  }, [rects]);

  const elsewhere = located && !located.rects.has(page) ? [...located.rects.keys()][0] : undefined;
  const shownWidth = width * ZOOMS[zoom];

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="pdf-viewer">
      <div className="border-rule flex flex-wrap items-center gap-1 border-b px-3 py-2">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={draft("Previous page")}
          disabled={page <= 1}
          onClick={() => setPage(page - 1)}
        >
          <ChevronLeftIcon aria-hidden />
        </Button>
        <span className="text-xs tabular-nums" data-testid="pdf-page-number">
          Page {page} of {doc.numPages}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={draft("Next page")}
          disabled={page >= doc.numPages}
          onClick={() => setPage(page + 1)}
        >
          <ChevronRightIcon aria-hidden />
        </Button>
        <span className="flex-1" />
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={draft("Zoom out")}
          disabled={zoom === 0}
          onClick={() => setZoom(zoom - 1)}
        >
          <ZoomOutIcon aria-hidden />
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={draft("Zoom in")}
          disabled={zoom === ZOOMS.length - 1}
          onClick={() => setZoom(zoom + 1)}
        >
          <ZoomInIcon aria-hidden />
        </Button>
      </div>
      {elsewhere !== undefined && (
        <p className="px-3 py-1 text-xs">
          <Button variant="link" size="sm" onClick={() => setPage(elsewhere)}>
            {draft(`The highlight is on page ${elsewhere}`)}
          </Button>
        </p>
      )}
      <p className="sr-only" role="status">
        {drawn?.page === page
          ? `Page ${page} of ${doc.numPages}${rects.length ? ", cited passage highlighted" : ""}`
          : ""}
      </p>
      <div
        ref={scroller}
        tabIndex={0}
        role="region"
        aria-label={draft("PDF page")}
        // A sideways bar only once the reader zooms in; at fit width there is none.
        className={`min-h-48 flex-1 overflow-y-auto ${zoom === 0 ? "overflow-x-hidden" : "overflow-x-auto"}`}
      >
        <div
          className="relative isolate bg-white"
          style={{ width: shownWidth || "100%", height: shownWidth * (drawn?.ratio ?? 1.3) }}
          data-testid="pdf-page"
          data-page={drawn?.page ?? ""}
          data-method={passage ? (located?.method ?? "") : ""}
        >
          <canvas
            ref={canvas}
            role="img"
            aria-label={`Page ${page} of ${title}`}
            className="block size-full"
          />
          {rects.map((r, i) => (
            <div
              key={i}
              aria-hidden
              data-testid="pdf-highlight"
              className="bg-highlighter pointer-events-none absolute mix-blend-multiply"
              style={{
                left: `${r.x0 * 100}%`,
                top: `${r.y0 * 100}%`,
                width: `${(r.x1 - r.x0) * 100}%`,
                height: `${(r.y1 - r.y0) * 100}%`,
              }}
            />
          ))}
        </div>
        {/* The picture says nothing to a screen reader: the page's words do. */}
        <p className="sr-only">{drawn?.page === page ? drawn.text : ""}</p>
      </div>
    </div>
  );
}
