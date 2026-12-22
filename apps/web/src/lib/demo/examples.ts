/**
 * The example shown in the question box before anything is typed. Each demo topic has one its own
 * papers can answer; a student's own topics get a neutral one, because nothing is known about
 * what they have uploaded. The first demo topic's example is the one the box always had.
 */
import { draft } from "@/lib/copy";

/** For anything that is not a known demo topic: it makes no claim about the papers. */
export const NEUTRAL_EXAMPLE = draft(
  "For example, what method did the authors use, and what did they find?",
);

/** By the demo topic's slug (D40). A new demo topic gets a line here; without one it shows the neutral example. */
export const TOPIC_EXAMPLES: Record<string, string> = {
  rag: draft("For example, how can hallucinations be detected?"),
  exoplanets: draft("For example, which gases did JWST detect in the atmosphere of WASP-39b?"),
  "remote-work": draft(
    "For example, how much of the rise in working from home lasted after the COVID-19 lockdowns?",
  ),
};

/** The example for the demo topic with this slug, or the neutral one. */
export function exampleQuestion(slug: string | null | undefined): string {
  return (slug && TOPIC_EXAMPLES[slug]) || NEUTRAL_EXAMPLE;
}
