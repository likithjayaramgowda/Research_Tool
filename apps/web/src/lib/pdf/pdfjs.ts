/**
 * PDF.js, loaded only when a PDF is first shown: it is large, and most visits never open one.
 * The "legacy" build is used because the default one needs very new browsers.
 */
export async function loadPdfjs() {
  const pdfjs = await import("pdfjs-dist/legacy/build/pdf.mjs");
  const files = `/pdfjs/${pdfjs.version}`;
  pdfjs.GlobalWorkerOptions.workerSrc = `${files}/pdf.worker.min.mjs`;
  return {
    pdfjs,
    open: (data: Uint8Array) =>
      pdfjs.getDocument({
        data,
        standardFontDataUrl: `${files}/standard_fonts/`,
        cMapUrl: `${files}/cmaps/`,
        cMapPacked: true,
        wasmUrl: `${files}/wasm/`,
      }),
  };
}
