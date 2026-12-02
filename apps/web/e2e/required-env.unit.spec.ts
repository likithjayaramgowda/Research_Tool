import { expect, test } from "@playwright/test";

import {
  REQUIRED_PRODUCTION_ENV,
  assertProductionEnv,
  missingProductionEnv,
} from "../src/lib/required-env";

const NAMES = [
  "NEXT_PUBLIC_SUPABASE_URL",
  "NEXT_PUBLIC_SUPABASE_ANON_KEY",
  "NEXT_PUBLIC_SITE_URL",
  "NEXT_PUBLIC_SUPPORT_EMAIL",
  "TURNSTILE_SITE_KEY",
  "CRON_SECRET",
];

function full(): Record<string, string> {
  return { VERCEL_ENV: "production", ...Object.fromEntries(NAMES.map((n) => [n, "x"])) };
}

test("the required list is exactly the six production variables", () => {
  expect([...REQUIRED_PRODUCTION_ENV].sort()).toEqual([...NAMES].sort());
});

test("production with everything present passes", () => {
  expect(missingProductionEnv(full())).toEqual([]);
  expect(() => assertProductionEnv(full())).not.toThrow();
});

for (const name of NAMES) {
  test(`production without ${name} fails and names it`, () => {
    const env = full();
    delete env[name];
    expect(missingProductionEnv(env)).toEqual([name]);
    expect(() => assertProductionEnv(env)).toThrow(name);
  });

  test(`production with ${name} empty or blank counts as missing`, () => {
    for (const blank of ["", "   "]) {
      expect(missingProductionEnv({ ...full(), [name]: blank })).toEqual([name]);
    }
  });
}

test("the error names every missing variable and never a value", () => {
  const env = {
    ...full(),
    CRON_SECRET: "",
    NEXT_PUBLIC_SITE_URL: "",
    TURNSTILE_SITE_KEY: "s3cret-value",
  };
  delete (env as Record<string, string>).NEXT_PUBLIC_SUPPORT_EMAIL;
  let message = "";
  try {
    assertProductionEnv(env);
  } catch (e) {
    message = (e as Error).message;
  }
  expect(message).toContain("CRON_SECRET");
  expect(message).toContain("NEXT_PUBLIC_SITE_URL");
  expect(message).toContain("NEXT_PUBLIC_SUPPORT_EMAIL");
  expect(message).not.toContain("TURNSTILE_SITE_KEY");
  expect(message).not.toContain("s3cret-value");
});

test("preview builds skip the check even with nothing set", () => {
  expect(missingProductionEnv({ VERCEL_ENV: "preview" })).toEqual([]);
  expect(() => assertProductionEnv({ VERCEL_ENV: "preview" })).not.toThrow();
});

test("development, and an unset VERCEL_ENV (local, CI), skip the check", () => {
  expect(missingProductionEnv({ VERCEL_ENV: "development" })).toEqual([]);
  expect(missingProductionEnv({})).toEqual([]);
  expect(() => assertProductionEnv({})).not.toThrow();
});
