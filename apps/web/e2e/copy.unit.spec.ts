import { expect, test } from "@playwright/test";

import { draft } from "../src/lib/copy";

test("draft returns the wording unchanged, with no visible marker", () => {
  expect(draft("No papers yet.")).toBe("No papers yet.");
  expect(draft("")).toBe("");
});
