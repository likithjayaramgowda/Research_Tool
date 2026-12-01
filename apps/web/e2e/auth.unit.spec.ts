import { expect, test } from "@playwright/test";

import {
  accessFor,
  allows,
  authCallbackUrl,
  demoTargetFor,
  redirectFor,
  safeNextPath,
  signInPathFor,
} from "../src/lib/auth/paths";
import { signInErrorMessage } from "../src/lib/auth/sign-in-error";
import { sessionKind, viewerFromClaims } from "../src/lib/auth/viewer";

// Pure auth rules, no browser. The browser tests in auth-*.spec.ts check the same rules end to end.

test.describe("accessFor", () => {
  test("the library needs a Google account", () => {
    expect(accessFor("/app")).toBe("user");
    expect(accessFor("/app/papers/1")).toBe("user");
  });
  test("the demo needs any session", () => {
    expect(accessFor("/demo")).toBe("session");
    expect(accessFor("/demo/x")).toBe("session");
  });
  test("everything else is public, including look-alike paths", () => {
    for (const path of ["/", "/sign-in", "/design", "/apple", "/demos", "/application"]) {
      expect(accessFor(path)).toBe("public");
    }
  });
});

test("allows", () => {
  expect(allows("user", "user")).toBe(true);
  expect(allows("user", "anonymous")).toBe(false);
  expect(allows("user", "none")).toBe(false);
  expect(allows("session", "anonymous")).toBe(true);
  expect(allows("session", "user")).toBe(true);
  expect(allows("session", "none")).toBe(false);
  expect(allows("public", "none")).toBe(true);
});

test.describe("safeNextPath", () => {
  test("keeps paths on this site, query included", () => {
    expect(safeNextPath("/demo", "/app")).toBe("/demo");
    expect(safeNextPath("/app?tab=cards", "/app")).toBe("/app?tab=cards");
  });
  test("falls back for anything that could leave the site", () => {
    for (const raw of [
      null,
      undefined,
      "",
      "demo",
      "https://evil.example",
      "//evil.example",
      "/\\evil.example",
      "/\t/evil.example",
      "/\n/evil.example",
      "javascript:alert(1)",
    ]) {
      expect(safeNextPath(raw, "/app")).toBe("/app");
    }
  });
});

test("demoTargetFor keeps a demo destination and never sends a demo session to the library", () => {
  expect(demoTargetFor("/demo")).toBe("/demo");
  expect(demoTargetFor("/demo?q=1")).toBe("/demo?q=1");
  expect(demoTargetFor("/app")).toBe("/demo");
  expect(demoTargetFor("/")).toBe("/demo");
});

test("signInPathFor encodes where the visitor was going", () => {
  expect(signInPathFor("/app?x=1")).toBe("/sign-in?next=%2Fapp%3Fx%3D1");
});

test("authCallbackUrl builds on the configured site, with or without a trailing slash", () => {
  expect(authCallbackUrl("http://localhost:3000", "/demo")).toBe(
    "http://localhost:3000/auth/callback?next=%2Fdemo",
  );
  expect(authCallbackUrl("https://litlens.example/", "/app")).toBe(
    "https://litlens.example/auth/callback?next=%2Fapp",
  );
});

test.describe("redirectFor", () => {
  test("sends visitors without the right session to sign-in", () => {
    expect(redirectFor("/app", "", "none")).toBe("/sign-in?next=%2Fapp");
    expect(redirectFor("/app", "?x=1", "anonymous")).toBe("/sign-in?next=%2Fapp%3Fx%3D1");
    expect(redirectFor("/demo", "", "none")).toBe("/sign-in?next=%2Fdemo");
  });
  test("lets the right sessions through", () => {
    expect(redirectFor("/demo", "", "anonymous")).toBeNull();
    expect(redirectFor("/app", "", "user")).toBeNull();
    expect(redirectFor("/", "", "none")).toBeNull();
  });
  test("sends a signed-in user away from sign-in, but not an anonymous one", () => {
    expect(redirectFor("/sign-in", "", "user")).toBe("/app");
    expect(redirectFor("/sign-in", "", "anonymous")).toBeNull();
    expect(redirectFor("/sign-in", "", "none")).toBeNull();
  });
});

test.describe("viewerFromClaims", () => {
  const base = { sub: "u1", session_id: "s1" };

  test("a Google user, named from user_metadata", () => {
    expect(
      viewerFromClaims({
        ...base,
        is_anonymous: false,
        email: "ada@example.com",
        user_metadata: { full_name: "Ada Lovelace", name: "Ada" },
      }),
    ).toEqual({
      userId: "u1",
      sessionId: "s1",
      isAnonymous: false,
      name: "Ada Lovelace",
      email: "ada@example.com",
    });
  });

  test("falls back to `name`, then to no name (a linked demo session has none)", () => {
    expect(viewerFromClaims({ ...base, user_metadata: { name: "Ada" } })?.name).toBe("Ada");
    expect(viewerFromClaims({ ...base, user_metadata: {} })?.name).toBeNull();
    expect(viewerFromClaims({ ...base, user_metadata: { full_name: "  " } })?.name).toBeNull();
  });

  test("an anonymous session has no name or email and needs no profile", () => {
    const viewer = viewerFromClaims({ ...base, is_anonymous: true, email: "" });
    expect(viewer).toEqual({
      userId: "u1",
      sessionId: "s1",
      isAnonymous: true,
      name: null,
      email: null,
    });
    expect(sessionKind(viewer)).toBe("anonymous");
  });

  test("anything that is not a session gives null", () => {
    expect(viewerFromClaims(null)).toBeNull();
    expect(viewerFromClaims(undefined)).toBeNull();
    expect(viewerFromClaims({ sub: "u1" })).toBeNull();
    expect(viewerFromClaims({ session_id: "s1" })).toBeNull();
    expect(viewerFromClaims({ sub: 7, session_id: "s1" })).toBeNull();
  });

  test("is_anonymous must be exactly true; anything else is a user", () => {
    expect(viewerFromClaims({ ...base, is_anonymous: "true" })?.isAnonymous).toBe(false);
  });
});

test("sessionKind", () => {
  expect(sessionKind(null)).toBe("none");
  expect(sessionKind(viewerFromClaims({ sub: "u", session_id: "s" }))).toBe("user");
});

test("signInErrorMessage never echoes an unknown code", () => {
  expect(signInErrorMessage(null)).toBeNull();
  expect(signInErrorMessage("")).toBeNull();
  expect(signInErrorMessage("identity_already_exists")).toContain("already has a LitLens library");
  expect(signInErrorMessage("captcha")).toContain("check that you are a person");
  const crafted = signInErrorMessage("<b>send your password to x</b>");
  expect(crafted).not.toContain("password");
  expect(crafted).toBe("Sign-in did not finish. Please try again.");
});
