import { expect, test } from "@playwright/test";

import { ISSUES_URL, supportEmail } from "../src/lib/site";

test("supportEmail accepts an ordinary address and trims it", () => {
  expect(supportEmail("help@example.com")).toBe("help@example.com");
  expect(supportEmail("  help@example.com \n")).toBe("help@example.com");
  expect(supportEmail("first.last+litlens@mail.example.co.uk")).toBe(
    "first.last+litlens@mail.example.co.uk",
  );
});

test("supportEmail is null when unset, empty or blank (never a broken mailto link)", () => {
  expect(supportEmail(undefined)).toBeNull();
  expect(supportEmail("")).toBeNull();
  expect(supportEmail("   ")).toBeNull();
});

test("supportEmail refuses anything that is not a plain address", () => {
  for (const bad of [
    "help",
    "help@",
    "@example.com",
    "help@example",
    "he lp@example.com",
    "a@b@example.com",
    "Help <help@example.com>",
    'help"@example.com',
    "help@example.com, other@example.com",
    "javascript:alert(1)",
  ]) {
    expect(supportEmail(bad), bad).toBeNull();
  }
});

test("the issues link points at the public repository", () => {
  expect(ISSUES_URL).toBe("https://github.com/likithjayaramgowda/Research_Tool/issues");
});
