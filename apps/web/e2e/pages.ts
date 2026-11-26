import { ANONYMOUS_STATE, NO_SESSION, USER_STATE } from "./support/env";

/**
 * The pages every visual and accessibility check walks through, each as the visitor who would
 * really see it (slice 0.4): sign-in with no session, the demo as an anonymous demo session, and
 * the library as a signed-in user.
 */
export const PAGES = [
  { name: "home", path: "/", state: NO_SESSION },
  { name: "demo", path: "/demo", state: ANONYMOUS_STATE },
  { name: "app", path: "/app", state: USER_STATE },
  { name: "sign-in", path: "/sign-in", state: NO_SESSION },
  { name: "design", path: "/design", state: NO_SESSION },
];

export const THEMES = ["light", "dark"] as const;

export const VIEWPORTS = [
  { name: "1280", width: 1280, height: 800 },
  { name: "390", width: 390, height: 844 },
] as const;
