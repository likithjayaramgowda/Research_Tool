// Canned replies of POST /api/v1/questions, for states a live run cannot make on demand.

/** An answer from a paper whose title is known and whose authors and year are not. */
export const NO_AUTHOR_ANSWER = {
  status: "answered",
  message: null,
  question: "How does the decoder avoid seeing later positions?",
  sentences: [{ id: "s1", text: "The decoder masks later positions.", citations: ["c1"] }],
  sources: [
    {
      chunk_id: "c1",
      paper_id: "p1",
      page_start: 3,
      page_end: 3,
      section: "3.1 Encoder and Decoder Stacks",
      text: "We modify the self-attention sub-layer to prevent attending to later positions.",
    },
  ],
  papers: [
    {
      id: "p1",
      title: "Attention Is All You Need",
      authors: [],
      year: null,
      journal: null,
      volume: null,
      issue: null,
      page_range: null,
      doi: null,
      publisher: null,
      page_count: 15,
    },
  ],
  removed: 0,
  not_covered: null,
  remaining: 9,
  model: null,
  prompt_version: null,
  usage: null,
  timing: {},
};

/** "I can't find this", with the model's note about what is missing. */
export const NOT_FOUND = {
  status: "no_evidence",
  message: null,
  question: "How is faithfulness computed?",
  sentences: [],
  sources: [],
  papers: [],
  removed: 0,
  not_covered: "the formula for the faithfulness score",
  remaining: 9,
  model: null,
  prompt_version: null,
  usage: null,
  timing: {},
};

/** The body of a streamed reply that holds only its final event. */
export const finalOnly = (answer: object) => ({
  status: 200,
  contentType: "application/x-ndjson",
  body: JSON.stringify({ type: "final", answer }) + "\n",
});
