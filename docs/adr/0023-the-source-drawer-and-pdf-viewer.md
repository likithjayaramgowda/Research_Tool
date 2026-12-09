# 23. The source drawer and the PDF viewer

Date: 2026-12-09. Status: accepted. Slice 2.4 (D38, D37a, D17, D27).

## Context

A citation must lead to the page it came from, with the passage highlighted. The rule that
matters most is that a highlight must never be wrong: yellow means evidence (D17).

## Decisions

1. **PDF.js directly (`pdfjs-dist`, Apache-2.0), not the `react-pdf` wrapper.** We draw our own
   highlight layer and need only "render a page" and "read its text". The legacy build is used
   so older browsers work. It is imported only when a drawer first opens; its worker, fonts,
   character maps and image decoders are copied to `public/pdfjs/<version>/` at build time.
2. **The browser asks Storage for the signed URL itself**, with the visitor's session. The
   existing select policy on the bucket decides (own folder, or `demo/` for every session), so
   no API route, no service key and no migration. URLs live 60 seconds: the whole file is
   downloaded at once and kept in memory for the page (at most three papers).
3. **Stored boxes are checked before they are believed.** A box covers a whole paragraph and a
   chunk may hold only part of one, so boxes are painted only if at least 90% of the text under
   each of them is the passage's. Otherwise the passage's words are matched against the page's
   text layer. If under half of the passage is found either way, nothing is painted and the
   drawer shows the page with the passage text.
4. **The drawer is a side panel from 1024px, and a full-screen dialog below.** A panel, not an
   overlay, so the answer stays readable and the next chip can be chosen.
5. **One page at a time**, fitted to the panel, with zoom. Cheap on phones.

## Measured (2026-12-09, local, the ten demo PDFs parsed by Docling, chunker v0)

546 non-reference passages: 302 highlighted from boxes, 221 by text, 23 not at all (16 captions,
6 tables, 1 body). No passage was highlighted when searched for on a wrong page (545 tries). All
27 passages cited by the demo drafts were highlighted. Production's chunks were made by the same
code but were not read for this.

## Consequences and limits

* Highlights are by whole lines of the text layer, so a passage starting mid-line may colour the
  rest of that line only when most of it is the passage.
* Formulas and figure text inside a passage are often left uncoloured.
* The thresholds were chosen on these ten papers, all arXiv LaTeX. Other layouts are untested.
* A passage that starts at the very foot of its cited page may be highlighted only on the next
  one; the drawer says so and offers the jump.
* The page picture has a hidden text copy for screen readers, but no selectable text layer.
