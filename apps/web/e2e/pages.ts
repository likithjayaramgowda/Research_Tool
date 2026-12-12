import { ANONYMOUS_STATE, NO_SESSION, USER_STATE } from "./support/env";

/**
 * The pages every visual and accessibility check walks through, each as the visitor who would
 * really see it (slice 0.4): sign-in with no session, the demo as an anonymous demo session, and
 * the library as a signed-in user.
 */
export const PAGES: {
  name: string;
  path: string;
  // A saved session file, or no session at all.
  state: string | typeof NO_SESSION;
  ready?: string;
  /** Show the fixed demo library (support/demo.ts) instead of what the local database holds. */
  mockDemo?: boolean;
}[] = [
  { name: "home", path: "/", state: NO_SESSION },
  // `ready`: what has to be on screen before the shot, for parts that arrive after the page:
  // the allowance from the activity ping, and the Turnstile check finishing.
  {
    name: "demo",
    path: "/demo",
    state: ANONYMOUS_STATE,
    ready: '[data-testid="suggested-question"]',
    mockDemo: true,
  },
  { name: "app", path: "/app", state: USER_STATE, ready: '[data-testid="allowance"]' },
  {
    name: "sign-in",
    path: "/sign-in",
    state: NO_SESSION,
    ready: '[data-testid="demo-sign-in"]:enabled',
  },
  { name: "design", path: "/design", state: NO_SESSION },
  { name: "privacy", path: "/privacy", state: NO_SESSION },
  { name: "how-it-works", path: "/how-it-works", state: NO_SESSION },
  { name: "account-deleted", path: "/account-deleted", state: NO_SESSION, ready: "main h1" },
];

export const THEMES = ["light", "dark"] as const;

export const VIEWPORTS = [
  { name: "1280", width: 1280, height: 800 },
  { name: "390", width: 390, height: 844 },
] as const;
