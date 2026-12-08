/** Shapes shared by the LitLens components. */

export type PaperStatus = "uploading" | "reading" | "ready" | "failed";

/** The five fields of a paper card. */
export interface PaperCardData {
  question: string;
  method: string;
  data: string;
  findings: string;
  limitations: string;
}

/** One author, kept as structured data so every citation style can format it. */
export interface Author {
  family: string;
  given: string;
  /** The name as the source printed it, when family and given are a guess (arXiv). */
  full?: string;
}

/** The citation styles LitLens can format into. */
export type CitationStyle = "apa" | "mla" | "chicago" | "harvard" | "ieee" | "vancouver";

/**
 * A paper's metadata, as far as it is known. Slice 1.2 will fill this from the parser, which may
 * not find everything, so everything except the id can be missing (see ADR 0006). Missing means
 * undefined or blank; the citation code shows a visible gap and never fills in a guess.
 */
export interface Paper {
  id: string;
  /** As printed on the paper, in title case. Styles that want sentence case convert it. */
  title: string;
  /** Empty when the parser found no authors. */
  authors: Author[];
  year?: number;
  journal?: string;
  volume?: string;
  issue?: string;
  /** Page range in the journal, with an en dash, for example "412–429". */
  articlePages?: string;
  /** Not printed for journal articles; kept for when books and reports are supported. */
  publisher?: string;
  /** The arXiv ID the paper prints, without a version. With no journal, cited as a preprint. */
  arxivId?: string;
  /** Number of pages in the uploaded PDF. */
  pageCount: number;
  status: PaperStatus;
  /** 0 to 100, only meaningful while uploading or reading. */
  progress?: number;
  card?: PaperCardData;
}

/** A passage of text in a paper that an answer can cite. */
export interface Passage {
  id: string;
  paperId: string;
  /** The page it starts on. */
  page: number;
  /** The page it ends on, when it runs onto another one. */
  pageEnd?: number;
  text: string;
}

export interface AnswerSentence {
  id: string;
  text: string;
  /** Passage ids. */
  citations: string[];
}

export interface AnswerData {
  id: string;
  question: string;
  sentences: AnswerSentence[];
  /** How many sentences were left out because they could not be checked (R5). */
  removed?: number;
}

/** One row of the comparison table: a paper's headline facts. */
export interface ComparisonRow {
  paperId: string;
  design: string;
  sample: string;
  duration: string;
  finding: string;
}

export type GapStatus = "studied" | "partly" | "not-studied";

/** One part of the student's idea, and whether each paper covers it. */
export interface GapRow {
  aspect: string;
  /** Keyed by paper id. */
  cells: Record<string, GapStatus>;
}

export interface GapCheckData {
  /** The student's own research idea, in their words. */
  idea: string;
  paperIds: string[];
  rows: GapRow[];
}
