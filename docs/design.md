# LitLens design system

LitLens is a reading tool for research students. Its promise is that **every answer can be checked
against its source**. The look is a light table for papers: white sheets on a cool desk,
ink-coloured text, and one highlighter yellow that only ever means "evidence".

See it live at `/design` (both modes, every token and component). The reasoning is in
[ADR 0003](adr/0003-design-system.md). Tokens live in `apps/web/src/app/globals.css`.

## Colour

Six colours, each with one job. Dark mode keeps the same meanings on a deep ink-navy desk.

| Token | Light | Dark | Job |
|---|---|---|---|
| `--desk` | `#E9EDF0` | `#0E1524` | App background |
| `--sheet` | `#FFFFFF` | `#17223A` | Reading surfaces: answers, passages, paper cards |
| `--ink` | `#18233A` | `#E9EDF0` | Text, primary buttons, focus rings |
| `--graphite` | `#5B6675` | `#A3AEBD` | Secondary text, borders, icons |
| `--highlighter` | `#FFE14D` | `#FFE14D` | Citations and highlighted passages **only** |
| `--alert` | `#B42318` | `#FF8A80` | Errors **only** |

Text on yellow is always ink-navy (`--on-highlighter`, `#18233A`) in both modes. The dark alert
colour is lighter so it keeps its contrast on navy. The shadcn names (`--background`, `--primary`,
`--border`, and so on) are mapped onto these six, so shadcn components follow the palette.

Contrast (WCAG relative luminance; AA needs 4.5 for text, 3 for large text and UI):

| Pair | Light | Dark |
|---|---|---|
| Ink on desk | 13.31 | 15.49 |
| Ink on sheet | 15.67 | 13.45 |
| Graphite on desk | 4.95 | 8.12 |
| Graphite on sheet | 5.83 | 7.05 |
| Ink on highlighter | 12.03 | 12.03 |
| Alert on sheet | 6.57 | 6.94 |
| Dimmed ink (65%) on sheet | 4.97 | 6.47 |

Form-field outlines use full graphite (5.8:1). Dividers use graphite at 35% and are decorative.

## Type

- **Literata** (variable, `next/font`): headings, answers, passages, paper titles. Reading text is
  17px with line-height 1.6 and `max-width: 70ch` (the `.reading` class).
- **Atkinson Hyperlegible Next** (variable, `next/font`): UI, buttons, labels, metadata. 15px base.
- **Scale, about 1.25:** 13, 15, 17, 21, 26, 33, 41, 52 px, as Tailwind `text-xs` to `text-4xl`.
- **Weights:** 400 and 600 only. Never 500 or 700.

## Shape

| Radius | Used for |
|---|---|
| 4px (`rounded-md`) | Controls: buttons, inputs |
| 6px (`rounded-lg` and up) | Sheets, dialogs, menus |
| Pill | Citation chips and nothing else |

## Processing in the library

A paper's row says its stage in words (reading the pages, splitting into passages, indexing the
passages), with a percentage and a bar that jumps to each value without animation (D19). Ready has
a tick. A failure says why in a sentence, in alert red with an icon; delete stays available.
Wording is in `lib/uploads/processing.ts`, all `draft()`.

## The lens

Choosing a citation chip brings its source into focus.

1. The source sheet scrolls so the passage is centred.
2. The passage gets the yellow highlight.
3. Every other passage dims to 65% opacity. Ink text at 65% is 4.97:1 on the light sheet and 6.47:1
   on the dark one, above the 3:1 floor in the brief and above AA's 4.5:1.

It is animated with Motion in 150 ms (the cap is 200 ms), and is instant under
`prefers-reduced-motion`. Keyboard: Tab to a chip, Enter or Space chooses it, Escape clears it.
A visually hidden live region announces the focused passage to screen readers.

The dimming applies to the source sheet only. The answer stays at full contrast, because it is
what the reader is still reading.

Code: `components/litlens/lens.tsx` (state, scrolling), `citation-chip.tsx`, `source-passage.tsx`,
`source-sheet.tsx`. On the reading desk the drawer (`source-drawer.tsx`, `pdf-viewer.tsx`) shows
the focused passage on its PDF page; Escape closes the drawer.

## Rules

Do:
- Left-align text and use generous whitespace. Show hierarchy with type and spacing.
- Keep a visible focus ring on everything interactive (2px ink, pale ink on dark).
- Make layouts work at 360px wide with no sideways scrolling.
- Respond to `prefers-reduced-motion` and `prefers-color-scheme`.
- Wrap placeholder wording in `draft("...")` (`src/lib/copy.ts`) so it is easy to find and
  replace: `grep -rn 'draft(' apps/web/src`. Never put a marker in the visible text; until slice
  0.4b it was a visible `TODO(copy): ` prefix, which showed on public pages. The `/design`
  specimen page (unlinked, not indexed) still uses the old prefix on its sample strings.

Never:
- Gradients.
- Grids of shadowed cards.
- One radius on everything.
- All-caps labels.
- Small labels above headings.
- Arrows added to button text.
- Monospace for small labels.
- Text joined with dots.
- Yellow for anything but citations and highlighted passages. Red for anything but errors.
- Motion that is not a response to an action. The exceptions: the demo loop on home, sign-in and
  the empty library (see "Demo loop"), and the hero lens example, which plays once.
- Motion on a reading surface (library, answer column, source panel) unless the reader caused it.

## Components

shadcn/ui (Base UI flavour) restyled to the tokens: Button, Input, Textarea, Tabs (underline
style), Dialog, Sheet (drawer), Tooltip, DropdownMenu, Sonner toasts, Skeleton, Progress,
ScrollArea.

LitLens components in `apps/web/src/components/litlens/`:

| Component | What it is |
|---|---|
| `CitationChip` | The pill that names a source, such as "Calloway 2023, p. 4". A real button. |
| `SourcePassage` | A quoted passage; idle, focused (yellow) or dimmed. |
| `SourceSheet` | The scrolling sheet of passages grouped by paper. |
| `ReferenceList` | The reference list under an answer, with gap markers and a Copy button. |
| `Answer` | Sentences as one paragraph, each in a `data-sentence-id` span, followed by its chips. The last word is bound to the first chip (no wrapping between them) so a chip never starts a line; hovering or focusing a chip tints its sentence (ink wash, never yellow). Chips carry `data-cites` and the accessible name "Source: " plus their visible text. |
| `PaperRow` | A library row with status Uploading, Reading, Ready or Failed. |
| `PaperCard` | Title plus Question, Method, Data, Findings, Limitations. |
| `UploadDropzone` | Drag or choose PDFs. UI only. |
| `EmptyState` | Title, description and an optional action; neutral or error. |
| `ComparisonTable` | Papers side by side: design, sample, duration, main finding. |
| `GapGrid` | Gap Check: parts of the student's idea against each paper. Status is icon plus words. |
| `DemoLoop` | Live background of the real interaction replaying (home, sign-in, empty library). See "Demo loop". |
| `HeroLens` | The landing page's working example of the lens. Plays once, then waits. |
| `AppShell` | The three-pane reading desk, with `LibraryPane` and `ConversationPane`. |

Sample data is in `apps/web/src/lib/fixtures.ts`. Every paper in it is invented.

## Demo loop

`DemoLoop` (`components/litlens/demo-loop.tsx`, [ADR 0005](adr/0005-motion-scope.md)) replays the
real interaction as a background: sheet settles, question types, answer appears a sentence at a
time, a chip appears and activates, the source passage lights up yellow, hold, fade, restart
(about 13.7 s). Variants: `full` (home), `quiet` (sign-in: 0.6x speed, fainter, plays once, and
no chips or highlight at all), `compact` (empty library). Built from the real components on
hardcoded data; one Motion timeline; transform and opacity only; static end state for first paint
and reduced motion; pauses off-screen and in hidden tabs; decorative (aria-hidden, inert).

**The highlighter is never faded (D27).** The loop is made quieter by `.demo-tone` in
`globals.css`, which mixes every colour token except `--highlighter` and `--on-highlighter` toward
what is behind the loop, never by lowering the loop's opacity: at 45% on the dark desk the yellow
became olive (#7A7136) and stopped meaning evidence. So the chips and the highlighted passage are
always true #FFE14D with ink text, and everything around them fades. (The yellow does pass through
partial opacity while it fades in, and when the whole stage fades between runs; it never rests
there.) Keep text clear of the loop: yellow behind text cannot meet AA contrast.

## Citation styles

The student picks a style (APA 7, MLA 9, Chicago author-date, Harvard, IEEE or Vancouver) from
the "Citations" menu and everything re-formats at once: the text on every chip, the way papers are
named in the library, source sheet and paper cards, and the reference list under each answer
(titled "References", "Works cited" or "Reference list" as the style requires, with a copy button).
The choice is remembered in the browser.

How it works: papers are stored as **structured data** (authors with family and given names, year,
journal, volume, issue, pages). Nothing is stored as ready-made citation text. `lib/citation.ts`
holds pure functions that format that data per style, so a new style is one more case in a few
functions and nothing else changes. The numbered styles (IEEE, Vancouver) number papers in the
order the answer first cites them.

Missing metadata ([ADR 0006](adr/0006-citation-styles-in-the-shell.md)): nothing is ever invented.
A missing journal, volume, issue or page range shows in place as a marked gap (`[volume missing]`,
words on a tinted chip). A paper missing an author, title or year says it cannot be formatted in
that style. Chips and names mark a missing year or author the same way. "Copy" copies exactly what
is shown, gaps included (`ReferenceList`, `referenceParts`).

Limits to know about: journal articles only; no DOIs, editors or books; sentence case for titles
cannot spot proper nouns; no handling of 7 or more authors. Always check against your own style
guide. Each style's rules are covered by tests in `e2e/citation.unit.spec.ts`.

Code: `lib/citation.ts`, `components/citation/` (provider and menu).

## Pages

- **`/` landing.** Hero with the headline and the live demo loop. Below it, a working example of
  the lens (plays once about 0.9 s after load, then waits; if the visitor chooses a chip first, it never plays). "Try the
  demo" goes to `/demo`, "Sign in with Google" to the `/sign-in` placeholder. Then "How it works"
  (upload, ask, check), then previews built from the real components (paper card, comparison
  table, Gap Check), then the footer.
- **`/demo` and `/app`.** The reading desk. Library (paper rows and the dropzone) on the left,
  Conversation in the middle. The **source drawer** is closed until a citation or a paper is
  chosen (D38): a side panel from 1024px, the whole screen below that. It holds the paper's page
  with the cited passage highlighted, and the passage in words. Esc or its close button closes it
  and gives the focus back to what opened it. Below 1024px the library is a drawer too. On the
  demo, suggested questions are listed on an empty page and wait behind a button afterwards.
- **The PDF page** stays white in dark mode. The highlight is `--highlighter` at full strength,
  multiplied onto the page (D27: never faded). If the passage cannot be found for certain,
  nothing is painted (ADR 0023).
- **`/sign-in`.** Placeholder.
- **`/design`.** Every token and component.

## Checking it

`pnpm --dir apps/web test:unit` runs the citation-format tests (no browser, under a second).

`pnpm --dir apps/web test:e2e` builds the site and, for each page (`/`, `/demo`, `/app`, `/sign-in`,
`/design`), in light and dark at 1280px and 390px: takes a screenshot (saved to `docs/screenshots/`), fails on any serious or critical axe
issue (WCAG 2.2 AA), and fails if the page scrolls sideways. It also tests the lens by mouse and
keyboard, the landing example's autoplay, the shell on wide and phone screens, switching citation
styles, reduced motion, the theme toggle, and runs axe on open overlays (drawer, bottom sheet,
menus). Screenshots of those interactive states are saved too.
