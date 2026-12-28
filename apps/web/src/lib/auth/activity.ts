/**
 * The once-per-session activity ping (D25), and the allowance it returns.
 *
 * `record_usage('activity')` stamps the user as active (so reading your library keeps your
 * papers alive under D9's 30-day clean-up) and returns what is left of today's allowance, so the
 * app never keeps its own copy of the numbers. It counts nothing.
 *
 * "Once per session" here means once per signed-in session per browser tab: the first page that
 * needs it calls it, and every later navigation, client-side or a reload, reuses the answer. It is
 * not once per account ever, because a Google session can stay signed in for weeks, and someone
 * reading daily in one long session would then never be stamped and could lose their papers.
 */

export interface AllowanceSummary {
  allowance: number;
  used: number;
  remaining: number;
}

/** What `record_usage('activity')` returns, in the app's spelling. */
export interface Allowance {
  questions: AllowanceSummary;
  gapChecks: AllowanceSummary;
  /** Null when the database predates paper cards (D43): the count is then simply not shown. */
  paperCards: AllowanceSummary | null;
}

/** Just the two Storage methods we use, so tests can pass a plain object. */
export interface KeyValueStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

function summary(value: unknown): AllowanceSummary | null {
  if (typeof value !== "object" || value === null) return null;
  const { allowance, used, remaining } = value as Record<string, unknown>;
  const counts = [allowance, used, remaining];
  if (!counts.every((n) => typeof n === "number" && Number.isInteger(n) && n >= 0)) return null;
  return { allowance: allowance as number, used: used as number, remaining: remaining as number };
}

/** The database's `{questions, gap_checks, paper_cards}` object, checked, or null otherwise. */
export function parseAllowance(value: unknown): Allowance | null {
  if (typeof value !== "object" || value === null) return null;
  const raw = value as Record<string, unknown>;
  const questions = summary(raw.questions);
  const gapChecks = summary(raw.gap_checks);
  const paperCards = summary(raw.paper_cards);
  return questions && gapChecks ? { questions, gapChecks, paperCards } : null;
}

/**
 * The allowance after a question was charged: the API says how many are left, and the number of
 * questions allowed today comes from the activity read (D25), never from a copy kept here.
 */
export function afterQuestion(allowance: Allowance, remaining: number): Allowance {
  const left = Math.max(0, Math.min(remaining, allowance.questions.allowance));
  return {
    ...allowance,
    questions: {
      allowance: allowance.questions.allowance,
      remaining: left,
      used: allowance.questions.allowance - left,
    },
  };
}

/** The allowance after a card was charged: the API says how many cards are left today. */
export function afterCard(allowance: Allowance, remaining: number): Allowance {
  const cards = allowance.paperCards;
  if (!cards) return allowance;
  const left = Math.max(0, Math.min(remaining, cards.allowance));
  return {
    ...allowance,
    paperCards: { allowance: cards.allowance, remaining: left, used: cards.allowance - left },
  };
}

/** Keeps the page's stored copy of the allowance in step, so a reload does not show a stale one. */
export function rememberAllowance(
  sessionId: string,
  allowance: Allowance,
  store: KeyValueStore | null,
) {
  write(store, activityKey(sessionId), allowance);
}

export function activityKey(sessionId: string): string {
  return `litlens:activity:${sessionId}`;
}

function read(store: KeyValueStore | null, key: string): Allowance | null {
  try {
    const text = store?.getItem(key);
    return text ? parseAllowance(JSON.parse(text)) : null;
  } catch {
    return null; // storage blocked (private window, disabled site data) or garbage in it
  }
}

function write(store: KeyValueStore | null, key: string, allowance: Allowance) {
  try {
    store?.setItem(
      key,
      JSON.stringify({
        questions: allowance.questions,
        gap_checks: allowance.gapChecks,
        ...(allowance.paperCards ? { paper_cards: allowance.paperCards } : {}),
      }),
    );
  } catch {
    // Storage blocked: the in-memory guard below still stops repeat pings on this page load.
  }
}

const inFlight = new Map<string, Promise<Allowance | null>>();

/**
 * Pings at most once per session: from `store` if this tab already pinged, else from a call
 * already on its way (two components, or React's development double-mount, asking at once),
 * else by calling `ping`. A failed ping is not remembered, so the next page can try again.
 * Resolves to the allowance, or null when it is unavailable.
 */
export function recordActivityOnce(
  sessionId: string,
  ping: () => Promise<unknown>,
  store: KeyValueStore | null,
): Promise<Allowance | null> {
  const key = activityKey(sessionId);
  const stored = read(store, key);
  if (stored) return Promise.resolve(stored);

  const pending = inFlight.get(key);
  if (pending) return pending;

  const request = ping()
    .then((value) => {
      const allowance = parseAllowance(value);
      if (allowance) write(store, key, allowance);
      else inFlight.delete(key);
      return allowance;
    })
    .catch(() => {
      inFlight.delete(key);
      return null;
    });
  inFlight.set(key, request);
  return request;
}

/** The header's allowance line, e.g. "3 questions left today". TODO(copy): wording. */
export function questionsLeftText(allowance: Allowance): string {
  const left = allowance.questions.remaining;
  if (left === 0) return "No questions left today";
  return `${left} ${left === 1 ? "question" : "questions"} left today`;
}

/** The line by the card buttons, e.g. "7 cards left today". TODO(copy): wording. */
export function cardsLeftText(allowance: Allowance): string | null {
  const cards = allowance.paperCards;
  if (!cards) return null;
  if (cards.remaining === 0) return "No cards left today";
  return `${cards.remaining} ${cards.remaining === 1 ? "card" : "cards"} left today`;
}
