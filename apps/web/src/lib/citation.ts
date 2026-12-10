/**
 * Citation formatting: turns a paper's structured data into text in a chosen style.
 *
 * Papers are stored as data (authors, year, journal...), never as ready-made citation text, so
 * switching style just re-runs these functions. They are pure (no React, no browser) so they are
 * easy to test. Relative imports only, so the test runner can load this file too.
 *
 * Covers journal articles and arXiv preprints (an arXiv ID and no journal). Not covered yet:
 * journal DOIs, editors, books, and style rules for 7 or more authors. Always check against your
 * own style guide.
 */
import type { AnswerData, Author, CitationStyle, Paper } from "./types";
import { draft } from "@/lib/copy";

export type StyleKind = "author-date" | "author-page" | "numbered";

export interface StyleInfo {
  id: CitationStyle;
  label: string;
  kind: StyleKind;
  /** What this style calls the list at the end: "References", "Works cited"... */
  listTitle: string;
}

export const CITATION_STYLES: StyleInfo[] = [
  { id: "apa", label: "APA 7", kind: "author-date", listTitle: "References" },
  { id: "mla", label: "MLA 9", kind: "author-page", listTitle: "Works cited" },
  { id: "chicago", label: "Chicago (author-date)", kind: "author-date", listTitle: "References" },
  { id: "harvard", label: "Harvard", kind: "author-date", listTitle: "Reference list" },
  { id: "ieee", label: "IEEE", kind: "numbered", listTitle: "References" },
  { id: "vancouver", label: "Vancouver", kind: "numbered", listTitle: "References" },
];

export const DEFAULT_CITATION_STYLE: CitationStyle = "apa";

export function isCitationStyle(value: unknown): value is CitationStyle {
  return CITATION_STYLES.some((s) => s.id === value);
}

export function styleInfo(style: CitationStyle): StyleInfo {
  return CITATION_STYLES.find((s) => s.id === style) ?? CITATION_STYLES[0];
}

/** A piece of a reference. `italic` marks journal titles and volumes, which styles italicise. */
export interface Part {
  text: string;
  italic?: boolean;
  /** A visible marker for a field the paper's metadata does not have, such as "[volume missing]". */
  gap?: boolean;
  /** The whole entry could not be formatted; `text` says why. */
  unusable?: boolean;
}

// --- Missing metadata (ADR 0006) ---------------------------------------------------------------
// Rule: never invent. A missing field is shown as a marked gap in its place, and an entry that
// lacks what a style cannot do without says so instead of rendering a malformed reference.

export type Field = "author" | "title" | "year" | "journal" | "volume" | "issue" | "page range";

/** The text shown in place of a missing field. */
export function gapText(field: Field): string {
  return draft(`[${field} missing]`);
}

/** What each style cannot do without. Today all six agree; the table lets one style differ later. */
const REQUIRED_FIELDS: Record<CitationStyle, Field[]> = {
  apa: ["author", "title", "year"],
  mla: ["author", "title", "year"],
  chicago: ["author", "title", "year"],
  harvard: ["author", "title", "year"],
  ieee: ["author", "title", "year"],
  vancouver: ["author", "title", "year"],
};

const has = (value: string | number | undefined | null): boolean =>
  value !== undefined && value !== null && String(value).trim() !== "";

/** The required fields this paper lacks for the style. Empty means the entry can be formatted. */
export function missingRequired(paper: Paper, style: CitationStyle): Field[] {
  return REQUIRED_FIELDS[style].filter((field) => {
    if (field === "author") return paper.authors.length === 0;
    if (field === "title") return !has(paper.title);
    return !has(paper.year);
  });
}

/** Why a reference cannot be formatted in the chosen style. */
export function unusableMessage(style: CitationStyle, missing: Field[]): string {
  return draft(
    `This reference cannot be formatted in ${styleInfo(style).label}. Missing: ${missing.join(", ")}.`,
  );
}

/** A field's value as a part, or a marked gap when it is missing. */
function field(
  value: string | undefined,
  name: Field,
  opts: { italic?: boolean; format?: (v: string) => string } = {},
): Part {
  if (!has(value)) return { text: gapText(name), gap: true };
  const text = opts.format ? opts.format(value!.trim()) : value!.trim();
  return opts.italic ? { text, italic: true } : { text };
}

const plain = (text: string): Part => ({ text });

const yearText = (paper: Paper): string => (has(paper.year) ? String(paper.year) : gapText("year"));

// --- Small helpers --------------------------------------------------------------------------

/** "Aisha Marie" gives ["A", "M"]. Hyphenated given names give both parts. */
function initialLetters(given: string): string[] {
  return given
    .split(/[\s-]+/)
    .filter(Boolean)
    .map((part) => part[0].toUpperCase());
}

/** "Calloway, A. M." (APA). */
function apaName(a: Author): string {
  return `${a.family}, ${initialLetters(a.given)
    .map((i) => `${i}.`)
    .join(" ")}`;
}

/** "Calloway, A.M." (Harvard). */
function harvardName(a: Author): string {
  return `${a.family}, ${initialLetters(a.given)
    .map((i) => `${i}.`)
    .join("")}`;
}

/** "Calloway AM" (Vancouver). */
function vancouverName(a: Author): string {
  return `${a.family} ${initialLetters(a.given).join("")}`;
}

/** "A. M. Calloway" (IEEE). */
function ieeeName(a: Author): string {
  return `${initialLetters(a.given)
    .map((i) => `${i}.`)
    .join(" ")} ${a.family}`;
}

/** "Calloway, Aisha Marie" (inverted full name, first author in MLA and Chicago). */
function invertedName(a: Author): string {
  return `${a.family}, ${a.given}`;
}

/** "Chidi Mbeki" (natural order, later authors in MLA and Chicago). */
function naturalName(a: Author): string {
  return `${a.given} ${a.family}`;
}

/**
 * Sentence case: lowercase the words, then capitalise the first letter and the first letter after
 * a colon, question mark or exclamation mark. A word (or part of a hyphenated one) with a capital
 * past its first letter is an acronym or a name ("RAG", "SelfCheckGPT"), and a capital standing
 * alone is a name too ("Dense X Retrieval"; not the article "A"). Both are kept, unless the whole
 * title is in capitals.
 * Limitation: it cannot know proper nouns, so "London" becomes "london".
 */
export function sentenceCase(title: string): string {
  const trimmed = title.trim();
  const shouting = !/\p{Ll}/u.test(trimmed);
  const lower = trimmed.replace(/[^\s\-–—:]+/g, (word) =>
    !shouting && (/.\p{Lu}/u.test(word) || /^(?!A\b)\p{Lu}$/u.test(word))
      ? word
      : word.toLowerCase(),
  );
  return lower.replace(
    /(^|[:?!]\s+)([a-z])/g,
    (_m, lead: string, ch: string) => lead + ch.toUpperCase(),
  );
}

/** The title with the full stop (or comma) a style puts after it, unless it already ends itself. */
function ended(title: string, mark = "."): string {
  return /[.?!]$/.test(title.trim()) ? title.trim() : `${title.trim()}${mark}`;
}

/**
 * Shortens the end of a page range to its changing digits, as Chicago and Vancouver do:
 * "412–429" becomes "412–29". Ranges that cannot be shortened are returned unchanged.
 */
export function abbreviateRange(range: string, dash: string): string {
  const [from, to] = range.split(/[–-]/);
  // Round hundreds keep full numbers ("100–112"), as do ranges that cannot be shortened.
  if (!from || !to || to.length < from.length || from.endsWith("00")) {
    return range.replace(/[–-]/, dash);
  }
  let i = 0;
  while (i < from.length - 2 && from[i] === to[i]) i += 1;
  return `${from}${dash}${to.slice(i)}`;
}

function joinWithAnd(names: string[], and: string, oxford: boolean): string {
  if (names.length <= 1) return names[0] ?? "";
  if (names.length === 2) return `${names[0]} ${and} ${names[1]}`;
  const head = names.slice(0, -1).join(", ");
  return `${head}${oxford ? "," : ""} ${and} ${names[names.length - 1]}`;
}

/** Family names for in-text use, according to how many authors each style lists. */
function familyNames(
  authors: Author[],
  opts: { and: string; oxford: boolean; listUpTo: number },
): string {
  const families = authors.map((a) => a.family);
  if (families.length === 0) return gapText("author");
  if (families.length > opts.listUpTo) return `${families[0]} et al.`;
  return joinWithAnd(families, opts.and, opts.oxford);
}

// --- In-text citations (what a citation chip says) -------------------------------------------

/** The longest title a citation chip shows. A chip never wraps, so a longer one would overflow a
 * phone. */
export const SHORT_TITLE_MAX = 32;
/** The longest name an @-mention shows. It sits in a sentence or a list, which can wrap, so there
 * is room for a whole phrase. */
export const MENTION_NAME_MAX = 50;

/** Words that start a new phrase: a title can be cut just before one ("Seven Failure Points |
 * When Engineering..."). */
const STARTS_A_PHRASE = new Set(
  "are by can for from in into is of on through to using via when where with without".split(" "),
);
/** Words that cannot end a name: "A Study of the…" reads as a mistake. */
const CANNOT_END = new Set([...STARTS_A_PHRASE, "a", "an", "and", "as", "at", "or", "the", "&"]);
/** The fewest words that still name a paper: "A Survey" could be any of them. */
const MIN_PHRASE_WORDS = 3;

/** The first whole phrase of at least three words, or null if there is none that fits. */
function firstPhrase(words: string[], max: number): string | null {
  for (let end = MIN_PHRASE_WORDS; end < words.length; end++) {
    const last = words[end - 1];
    const closed = /[?!.,;]$/.test(last) || /^[—–-]$/.test(words[end]);
    const next = STARTS_A_PHRASE.has(words[end].toLowerCase());
    if ((closed || next) && !CANNOT_END.has(last.toLowerCase())) {
      const phrase = words
        .slice(0, end)
        .join(" ")
        .replace(/[.,;]$/, "");
      return phrase.length <= max ? phrase : null;
    }
  }
  return null;
}

/**
 * A title short enough for a chip (or, with a larger `max`, for an @-mention): what comes before a colon ("Ragas: Automated..." gives
 * "Ragas"). A longer one is cut after its first whole phrase, or failing that between words, with
 * "…" when words were dropped (not after a "?" or "!", which already ends the name).
 */
export function shortTitle(title: string, max = SHORT_TITLE_MAX): string {
  const full = title.trim().replace(/\s+/g, " ");
  const head = full.split(":")[0].trim() || full;
  if (head.length <= max) return head;
  const words = head.split(" ");
  const phrase = firstPhrase(words, max);
  if (phrase) return /[?!]$/.test(phrase) ? phrase : `${phrase}…`;
  let kept = 0;
  while (words.slice(0, kept + 1).join(" ").length <= max) kept++;
  while (kept > 1 && CANNOT_END.has(words[kept - 1].toLowerCase())) kept--;
  // One word longer than the whole limit is simply cut.
  return `${kept ? words.slice(0, kept).join(" ") : head.slice(0, max)}…`;
}

/** What a paper is called when it is named with "@". */
export function mentionName(title: string): string {
  return shortTitle(title, MENTION_NAME_MAX);
}

/** Would this style's chip show a gap mark? Numbered chips name no author or year. */
function chipHasGap(paper: Paper, style: CitationStyle): boolean {
  const { kind } = styleInfo(style);
  if (kind === "numbered") return false;
  if (paper.authors.length === 0) return true;
  return kind === "author-date" && !has(paper.year);
}

/**
 * The text of a citation chip, for example "Calloway et al., 2023, p. 4" in APA.
 * `number` is the paper's place in the reference list; only the numbered styles use it.
 *
 * When the style needs an author or year the paper does not have, the chip names the paper by its
 * short title instead (D20): "Attention Is All You Need, p. 3". The reference list still marks
 * the gap, and with no title either, the chip keeps its gap marks.
 */
export function inTextLabel(
  paper: Paper,
  page: number,
  style: CitationStyle,
  number: number,
): string {
  if (chipHasGap(paper, style) && has(paper.title)) {
    return `${shortTitle(paper.title)}, p. ${page}`;
  }
  const year = yearText(paper);
  switch (style) {
    case "apa":
      return `${familyNames(paper.authors, { and: "&", oxford: false, listUpTo: 2 })}, ${year}, p. ${page}`;
    case "mla":
      return `${familyNames(paper.authors, { and: "and", oxford: false, listUpTo: 2 })} ${page}`;
    case "chicago":
      return `${familyNames(paper.authors, { and: "and", oxford: true, listUpTo: 3 })} ${year}, ${page}`;
    case "harvard":
      return `${familyNames(paper.authors, { and: "and", oxford: false, listUpTo: 3 })}, ${year}, p. ${page}`;
    case "ieee":
      return `[${number}, p. ${page}]`;
    case "vancouver":
      return `(${number}, p. ${page})`;
  }
}

/** How a paper is named in lists and headers, for example "Calloway et al., 2023". */
export function shortName(paper: Paper, style: CitationStyle): string {
  if (style === "mla") {
    return familyNames(paper.authors, { and: "and", oxford: false, listUpTo: 2 });
  }
  const opts =
    style === "chicago" || style === "harvard"
      ? { and: "and", oxford: style === "chicago", listUpTo: 3 }
      : { and: "&", oxford: false, listUpTo: 2 };
  return `${familyNames(paper.authors, opts)}, ${yearText(paper)}`;
}

/**
 * `shortName` for the Source panel: where it would show a gap, the paper's short title instead, as
 * on the chips (D20). With no title either, the gap marks stay.
 */
export function sourceName(paper: Paper, style: CitationStyle): string {
  const gap = paper.authors.length === 0 || (style !== "mla" && !has(paper.year));
  return gap && has(paper.title) ? shortTitle(paper.title) : shortName(paper, style);
}

// --- Reference list entries ------------------------------------------------------------------

function mlaAuthors(authors: Author[]): string {
  if (authors.length === 1) return `${invertedName(authors[0])}.`;
  if (authors.length === 2) return `${invertedName(authors[0])}, and ${naturalName(authors[1])}.`;
  return `${invertedName(authors[0])}, et al.`;
}

function chicagoAuthors(authors: Author[]): string {
  const [first, ...rest] = authors;
  const names = [invertedName(first), ...rest.map(naturalName)];
  if (names.length === 1) return `${names[0]}`;
  if (names.length === 2) return `${names[0]}, and ${names[1]}`;
  return `${names.slice(0, -1).join(", ")}, and ${names[names.length - 1]}`;
}

function apaAuthors(authors: Author[]): string {
  const names = authors.map(apaName);
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]}, & ${names[1]}`;
  return `${names.slice(0, -1).join(", ")}, & ${names[names.length - 1]}`;
}

/** True for a paper known from arXiv with no journal: nothing about a journal is "missing". */
export function isPreprint(paper: Paper): boolean {
  return has(paper.arxivId) && !has(paper.journal);
}

/**
 * A preprint's entry: arXiv in place of the journal, and the DOI arXiv gives every article
 * (https://info.arxiv.org/help/doi.html). It has no version, so it leads to the latest one.
 */
function preprintParts(paper: Paper, style: CitationStyle, number: number): Part[] {
  const id = paper.arxivId!.trim();
  const year = String(paper.year).trim();
  const doi = `10.48550/arXiv.${id}`;
  const url = `https://doi.org/${doi}`;
  const sentence = sentenceCase(paper.title);
  switch (style) {
    case "apa":
      return [
        plain(`${apaAuthors(paper.authors)} (${year}). `),
        { text: sentence, italic: true },
        plain(`${/[.?!]$/.test(sentence) ? "" : "."} arXiv. ${url}`),
      ];
    case "mla":
      return [
        plain(`${mlaAuthors(paper.authors)} “${ended(paper.title)}” `),
        { text: "arXiv", italic: true },
        plain(`, ${year}, ${url}.`),
      ];
    case "chicago":
      return [
        plain(
          `${chicagoAuthors(paper.authors)}. ${year}. “${ended(paper.title)}” Preprint, arXiv. ${url}.`,
        ),
      ];
    case "harvard":
      return [
        plain(
          `${joinWithAnd(paper.authors.map(harvardName), "and", false)} (${year}) ‘${sentence}’${/[?!]$/.test(sentence) ? "" : "."} arXiv. Available at: ${url}.`,
        ),
      ];
    case "ieee":
      return [
        plain(
          `[${number}] ${joinWithAnd(paper.authors.map(ieeeName), "and", true)}, “${ended(sentence, ",")}” ${year}, arXiv:${id}. doi: ${doi}.`,
        ),
      ];
    case "vancouver":
      return [
        plain(
          `${number}. ${paper.authors.map(vancouverName).join(", ")}. ${sentence} [preprint]. arXiv; ${year}. Available from: ${url}`,
        ),
      ];
  }
}

/**
 * The full reference-list entry for a paper, as parts so journals and volumes can be italic and
 * gaps can be marked. The same parts are shown on screen and copied, so the two cannot differ.
 * Missing journal, volume, issue or page range appear as visible gaps in their place; a paper
 * missing an author, title or year gives a single part saying it cannot be formatted.
 */
export function referenceParts(paper: Paper, style: CitationStyle, number: number): Part[] {
  const missing = missingRequired(paper, style);
  if (missing.length > 0) return [{ text: unusableMessage(style, missing), unusable: true }];
  if (isPreprint(paper)) return preprintParts(paper, style, number);

  const year = String(paper.year).trim();
  const journal = field(paper.journal, "journal", { italic: true });
  const volume = (italic: boolean) => field(paper.volume, "volume", { italic });
  const issue = field(paper.issue, "issue");
  const pages = (dash: string | null) =>
    field(paper.articlePages, "page range", {
      format: dash === null ? undefined : (v) => abbreviateRange(v, dash),
    });

  switch (style) {
    case "apa":
      return [
        plain(`${apaAuthors(paper.authors)} (${year}). ${ended(sentenceCase(paper.title))} `),
        journal,
        plain(", "),
        volume(true),
        plain("("),
        issue,
        plain("), "),
        pages(null),
        plain("."),
      ];
    case "mla":
      return [
        plain(`${mlaAuthors(paper.authors)} “${ended(paper.title)}” `),
        journal,
        plain(", vol. "),
        volume(false),
        plain(", no. "),
        issue,
        plain(`, ${year}, pp. `),
        pages(null),
        plain("."),
      ];
    case "chicago":
      return [
        plain(`${chicagoAuthors(paper.authors)}. ${year}. “${ended(paper.title)}” `),
        journal,
        plain(" "),
        volume(false),
        plain(" ("),
        issue,
        plain("): "),
        pages("–"),
        plain("."),
      ];
    case "harvard":
      return [
        plain(
          `${joinWithAnd(paper.authors.map(harvardName), "and", false)} (${year}) ‘${sentenceCase(paper.title)}’, `,
        ),
        journal,
        plain(", "),
        volume(false),
        plain("("),
        issue,
        plain("), pp. "),
        pages(null),
        plain("."),
      ];
    case "ieee":
      return [
        plain(
          `[${number}] ${joinWithAnd(paper.authors.map(ieeeName), "and", true)}, “${ended(sentenceCase(paper.title), ",")}” `,
        ),
        journal,
        plain(", vol. "),
        volume(false),
        plain(", no. "),
        issue,
        plain(", pp. "),
        pages(null),
        plain(`, ${year}.`),
      ];
    case "vancouver":
      return [
        plain(
          `${number}. ${paper.authors.map(vancouverName).join(", ")}. ${ended(sentenceCase(paper.title))} `,
        ),
        journal,
        plain(`. ${year};`),
        volume(false),
        plain("("),
        issue,
        plain("):"),
        pages("-"),
        plain("."),
      ];
  }
}

/** The same entry as plain text, for copying: exactly what is displayed, gaps included. */
export function referenceText(paper: Paper, style: CitationStyle, number: number): string {
  return referenceParts(paper, style, number)
    .map((p) => p.text)
    .join("");
}

// --- Whole answers ---------------------------------------------------------------------------

/**
 * The papers an answer cites, in the order the reference list should show them: first-cited first
 * for numbered styles, alphabetical by first author for the others. Each gets its number.
 */
export function referenceOrder(
  answer: AnswerData,
  passagePaperId: (passageId: string) => string | undefined,
  papers: Paper[],
  style: CitationStyle,
): { paper: Paper; number: number }[] {
  const firstCited: string[] = [];
  for (const sentence of answer.sentences) {
    for (const passageId of sentence.citations) {
      const paperId = passagePaperId(passageId);
      if (paperId && !firstCited.includes(paperId)) firstCited.push(paperId);
    }
  }
  const numberOf = (id: string) => firstCited.indexOf(id) + 1;
  const cited = firstCited
    .map((id) => papers.find((p) => p.id === id))
    .filter((p): p is Paper => p !== undefined)
    .map((paper) => ({ paper, number: numberOf(paper.id) }));
  if (styleInfo(style).kind === "numbered") return cited;
  return [...cited].sort((a, b) =>
    (a.paper.authors[0]?.family ?? "").localeCompare(b.paper.authors[0]?.family ?? ""),
  );
}
