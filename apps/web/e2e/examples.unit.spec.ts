import { expect, test } from "@playwright/test";

import { NEUTRAL_EXAMPLE, TOPIC_EXAMPLES, exampleQuestion } from "../src/lib/demo/examples";
import listed from "../src/lib/demo/papers.json";

test("each demo topic has its own example, and they differ from each other", () => {
  const examples = Object.values(TOPIC_EXAMPLES);
  expect(new Set(examples).size).toBe(examples.length);
  expect(examples).not.toContain(NEUTRAL_EXAMPLE);
  expect(exampleQuestion("rag")).toBe("For example, how can hallucinations be detected?");
  expect(exampleQuestion("exoplanets")).toContain("WASP-39b");
  expect(exampleQuestion("remote-work")).toContain("working from home");
});

test("every topic in the paper list has an example", () => {
  const slugs = new Set(listed.map((paper) => ("topic" in paper ? String(paper.topic) : "rag")));
  expect([...slugs].sort()).toEqual(["exoplanets", "rag", "remote-work"]);
  for (const slug of slugs) expect(TOPIC_EXAMPLES[slug], slug).toBeTruthy();
});

test("anything that is not a known demo topic gets the neutral example", () => {
  for (const slug of [null, undefined, "", "unknown-topic", "My papers"]) {
    expect(exampleQuestion(slug)).toBe(NEUTRAL_EXAMPLE);
  }
  // It says nothing about a subject, so it fits any student's papers.
  expect(NEUTRAL_EXAMPLE).not.toMatch(/RAG|retrieval|JWST|exoplanet|working from home/i);
});
