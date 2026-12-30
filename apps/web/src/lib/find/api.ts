/**
 * The browser's side of "Find papers" (D44). The API is on the same origin and is called with the
 * visitor's own access token. The browser never sends an address to fetch: it sends the id of a
 * result it was shown, and the server looks the record up again at its source.
 */
import { draft } from "@/lib/copy";

export type SourceName = "openalex" | "arxiv" | "semanticscholar";

export interface FoundPaper {
  /** What to send back to add it: "openalex:W123". */
  id: string;
  title: string | null;
  authors: string[];
  year: number | null;
  abstract: string | null;
  venue: string | null;
  doi: string | null;
  arxivId: string | null;
  /** The page about the paper at its source; already checked to be one of the known sites. */
  sourceLink: string | null;
  inTopic: boolean;
  /** True only if a copy may be kept (CC BY, CC BY-SA or CC0): the "Add to this topic" button. */
  canAdd: boolean;
  /** On arXiv and called open by the source: arXiv's own record is asked before the button. */
  checkLicence: boolean;
  licence: string | null;
  foundAt: SourceName[];
}

export interface Found {
  results: FoundPaper[];
  answeredBy: SourceName;
  fellBack: boolean;
  cached: boolean;
  searchesLeft: number;
}

export const SOURCE_LABEL: Record<SourceName, string> = {
  openalex: "OpenAlex",
  arxiv: "arXiv",
  semanticscholar: "Semantic Scholar",
};

const LICENCE_LABEL: Record<string, string> = {
  "cc-by": "CC BY",
  "cc-by-sa": "CC BY-SA",
  cc0: "CC0",
};

export function licenceLabel(licence: string | null): string | null {
  return licence ? (LICENCE_LABEL[licence] ?? null) : null;
}

/** Only pages on the three sources are ever linked to, whatever the server says. */
const LINK_PREFIXES = [
  "https://openalex.org/",
  "https://arxiv.org/abs/",
  "https://www.semanticscholar.org/paper/",
];

export function safeSourceLink(link: unknown): string | null {
  if (typeof link !== "string") return null;
  return LINK_PREFIXES.some((prefix) => link.startsWith(prefix)) && !/[\s"'<>]/.test(link)
    ? link
    : null;
}

const SOURCES: readonly string[] = ["openalex", "arxiv", "semanticscholar"];

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

/** One result as the API sends it, or null if it is not shaped like one. */
export function foundPaper(raw: unknown): FoundPaper | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.id !== "string" || r.id === "") return null;
  const authors = Array.isArray(r.authors)
    ? r.authors.filter((a): a is string => typeof a === "string")
    : [];
  const foundAt = Array.isArray(r.found_at)
    ? r.found_at.filter((s): s is SourceName => typeof s === "string" && SOURCES.includes(s))
    : [];
  return {
    id: r.id,
    title: text(r.title),
    authors,
    year: typeof r.year === "number" ? r.year : null,
    abstract: text(r.abstract),
    venue: text(r.venue),
    doi: text(r.doi),
    arxivId: text(r.arxiv_id),
    sourceLink: safeSourceLink(r.source_link),
    inTopic: r.in_topic === true,
    canAdd: r.can_add === true && licenceLabel(text(r.licence)) !== null,
    checkLicence: r.check_licence === true && text(r.arxiv_id) !== null,
    licence: text(r.licence),
    foundAt,
  };
}

export function foundFrom(body: unknown): Found | null {
  if (typeof body !== "object" || body === null) return null;
  const b = body as Record<string, unknown>;
  const by = b.answered_by;
  if (typeof by !== "string" || !SOURCES.includes(by) || !Array.isArray(b.results)) return null;
  return {
    results: b.results.map(foundPaper).filter((p): p is FoundPaper => p !== null),
    answeredBy: by as SourceName,
    fellBack: b.fell_back === true,
    cached: b.cached === true,
    searchesLeft: typeof b.searches_left === "number" ? b.searches_left : 0,
  };
}

const MESSAGES = {
  paper_query_invalid: draft("Type between 3 and 200 characters to search for."),
  searches_spent: draft("No paper searches are left for today. They come back tomorrow."),
  sources_unavailable: draft(
    "None of the paper sources answered just now. Try again in a few minutes.",
  ),
  result_unknown: draft("That result is not available any more. Search again."),
  cannot_add_licence: draft(
    "This paper's licence does not let LitLens keep a copy. Open it at its source.",
  ),
  download_failed: draft("The paper could not be downloaded. Open it at its source instead."),
  similar_unavailable: draft("Similar papers are not available for this paper."),
  anonymous_not_allowed: draft("Adding a paper needs a Google account."),
  not_signed_in: draft("Your session has ended. Sign in again."),
  topic_not_found: draft("That topic no longer exists. Reload the page."),
  paper_not_found: draft("This paper is no longer in your library."),
  paper_limit_reached: draft(
    "Your library already holds 30 papers. Delete one to make room for another.",
  ),
  storage_limit_reached: draft(
    "This file would take your library over 50 MB. Delete a paper to make room.",
  ),
  processing_full: draft("Processing is full this month. Uploads open again next month."),
  libraries_full: draft("LitLens has no room for another library at the moment."),
  student_limit_reached: draft(
    "You have reached this month's limit of 40 processed papers. Uploads open again next month.",
  ),
  supabase_unavailable: draft("The library could not be reached. Try again."),
  network: draft("The server could not be reached. Check your connection and try again."),
} as const;

export type FindErrorCode = keyof typeof MESSAGES;

export function isFindCode(code: unknown): code is FindErrorCode {
  return typeof code === "string" && Object.hasOwn(MESSAGES, code);
}

export class FindError extends Error {
  constructor(readonly code: FindErrorCode) {
    super(code);
    this.name = "FindError";
  }
}

export function findMessage(code: FindErrorCode): string {
  return MESSAGES[code];
}

export function toFindError(error: unknown): FindError {
  return error instanceof FindError ? error : new FindError("network");
}

export function errorCodeOf(status: number, body: unknown): FindErrorCode {
  const code = (body as { detail?: { code?: unknown } } | null)?.detail?.code;
  if (isFindCode(code)) return code;
  return status === 401 ? "not_signed_in" : "supabase_unavailable";
}

export interface FindApi {
  /** onlyOpen asks OpenAlex for the open licences we accept (arXiv papers still need arXiv). */
  search(query: string, topicId?: string, onlyOpen?: boolean): Promise<Found>;
  similar(paperId: string): Promise<Found>;
  similarAvailable(): Promise<boolean>;
  /** arXiv's own record of a paper's licence ("arxiv:2001.00001" is sent, not an address). */
  checkLicence(arxivId: string): Promise<{ canAdd: boolean; licence: string | null }>;
  /** Adds the result to the topic; the paper then goes through the upload path. */
  add(resultId: string, topicId?: string): Promise<void>;
}

export function findApi(accessToken: () => Promise<string | null>): FindApi {
  async function call(method: string, path: string, body?: unknown): Promise<unknown> {
    const token = await accessToken();
    if (!token) throw new FindError("not_signed_in");
    let response: Response;
    try {
      response = await fetch(`/api/v1${path}`, {
        method,
        headers: {
          Authorization: `Bearer ${token}`,
          ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new FindError("network");
    }
    const answer: unknown = await response.json().catch(() => null);
    if (!response.ok) throw new FindError(errorCodeOf(response.status, answer));
    return answer;
  }
  const found = (body: unknown): Found => {
    const parsed = foundFrom(body);
    if (!parsed) throw new FindError("supabase_unavailable");
    return parsed;
  };
  return {
    async search(query, topicId, onlyOpen) {
      const params = new URLSearchParams({ q: query });
      if (topicId) params.set("topic", topicId);
      if (onlyOpen) params.set("only_open", "true");
      return found(await call("GET", `/papers/search?${params.toString()}`));
    },
    async similar(paperId) {
      return found(await call("GET", `/papers/${encodeURIComponent(paperId)}/similar`));
    },
    async similarAvailable() {
      try {
        const answer = (await call("GET", "/papers/similar-available")) as {
          available?: unknown;
        } | null;
        return answer?.available === true;
      } catch {
        return false;
      }
    },
    async checkLicence(arxivId) {
      const params = new URLSearchParams({ result: `arxiv:${arxivId}` });
      const answer = (await call("GET", `/papers/check-licence?${params.toString()}`)) as {
        can_add?: unknown;
        licence?: unknown;
      } | null;
      const licence = typeof answer?.licence === "string" ? answer.licence : null;
      return { canAdd: answer?.can_add === true && licenceLabel(licence) !== null, licence };
    },
    async add(resultId, topicId) {
      await call("POST", "/papers/add", {
        result_id: resultId,
        ...(topicId ? { topic_id: topicId } : {}),
      });
    },
  };
}
