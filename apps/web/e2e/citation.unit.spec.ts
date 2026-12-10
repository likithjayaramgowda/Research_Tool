import { expect, test } from "@playwright/test";

import {
  abbreviateRange,
  gapText,
  inTextLabel,
  isCitationStyle,
  isPreprint,
  missingRequired,
  referenceOrder,
  referenceParts,
  referenceText,
  sentenceCase,
  shortName,
  MENTION_NAME_MAX,
  SHORT_TITLE_MAX,
  mentionName,
  shortTitle,
  sourceName,
} from "../src/lib/citation";
import { answer, papers, passageById } from "../src/lib/fixtures";
import type { CitationStyle, Paper } from "../src/lib/types";

// These test the pure formatting functions directly: no browser involved.
const threeAuthors = papers[0]; // Calloway, Mbeki and Trenholm
const TWO = papers[2]; // Ostrander and Veeran

test.describe("sentenceCase", () => {
  test("keeps acronyms and names with inner capitals", () => {
    expect(sentenceCase("SelfCheckGPT: Detecting Hallucinations in RAG")).toBe(
      "SelfCheckGPT: Detecting hallucinations in RAG",
    );
    expect(sentenceCase("Self-RAG: Aligning LLM-Assisted Evaluation")).toBe(
      "Self-RAG: Aligning LLM-assisted evaluation",
    );
  });

  test("a title in capitals is still lowercased", () => {
    expect(sentenceCase("SLEEP AND MEMORY: A REVIEW")).toBe("Sleep and memory: A review");
  });

  test("keeps the first letter and the first letter after a colon", () => {
    expect(sentenceCase("Timed Light Exposure and Circadian Drift: A Six-Week Field Trial")).toBe(
      "Timed light exposure and circadian drift: A six-week field trial",
    );
  });
});

test.describe("titles that were cased or punctuated wrongly (D38)", () => {
  const DENSE = "Dense X Retrieval: What Retrieval Granularity Should We Use?";
  const GEN = "Who Validates the Validators? Aligning LLM-Assisted Evaluation";

  test("a capital standing alone is kept, but not the article A", () => {
    expect(sentenceCase(DENSE)).toBe(
      "Dense X retrieval: What retrieval granularity should we use?",
    );
    expect(sentenceCase("Learning A Metric")).toBe("Learning a metric");
  });

  test("a capital follows a question or exclamation mark", () => {
    expect(sentenceCase(GEN)).toBe(
      "Who validates the validators? Aligning LLM-assisted evaluation",
    );
    expect(sentenceCase("Stop! Read This")).toBe("Stop! Read this");
  });

  const ALL: CitationStyle[] = ["apa", "mla", "chicago", "harvard", "ieee", "vancouver"];
  for (const style of ALL) {
    for (const [kind, extra] of [
      ["preprint", { journal: undefined, arxivId: "2312.06648" }],
      ["article", {}],
    ] as const) {
      test(`${style} ${kind}: no mark is added after a question mark`, () => {
        const paper: Paper = { ...threeAuthors, title: DENSE, ...extra };
        const text = referenceText(paper, style, 1);
        expect(text).toMatch(/use\?|Use\?/);
        // No "?." or "?,". (Harvard's comma after the closing quote separates the journal.)
        expect(text).not.toMatch(/\?[”’]?\.|\?[”]?,/);
      });
    }
  }

  test("an ordinary title still gets its full stop", () => {
    const paper: Paper = { ...threeAuthors, title: "Plain Words" };
    expect(referenceText(paper, "apa", 1)).toContain("Plain words. ");
    expect(referenceText(paper, "mla", 1)).toContain("“Plain Words.” ");
    expect(referenceText(paper, "ieee", 1)).toContain("“Plain words,” ");
  });
});

test.describe("abbreviateRange", () => {
  test("shortens to the changing digits", () => {
    expect(abbreviateRange("412–429", "–")).toBe("412–29");
    expect(abbreviateRange("201–224", "-")).toBe("201-24");
    expect(abbreviateRange("88–99", "–")).toBe("88–99");
  });
  test("keeps full numbers for round hundreds", () => {
    expect(abbreviateRange("100–112", "–")).toBe("100–112");
  });
});

test.describe("in-text labels, three authors, page 4", () => {
  const label = (style: Parameters<typeof inTextLabel>[2]) =>
    inTextLabel(threeAuthors, 4, style, 1);
  test("APA", () => expect(label("apa")).toBe("Calloway et al., 2023, p. 4"));
  test("MLA", () => expect(label("mla")).toBe("Calloway et al. 4"));
  test("Chicago", () => expect(label("chicago")).toBe("Calloway, Mbeki, and Trenholm 2023, 4"));
  test("Harvard", () => expect(label("harvard")).toBe("Calloway, Mbeki and Trenholm, 2023, p. 4"));
  test("IEEE", () => expect(label("ieee")).toBe("[1, p. 4]"));
  test("Vancouver", () => expect(label("vancouver")).toBe("(1, p. 4)"));
});

test.describe("in-text labels, two authors, page 2", () => {
  test("APA uses an ampersand", () => {
    expect(inTextLabel(TWO, 2, "apa", 1)).toBe("Ostrander & Veeran, 2020, p. 2");
  });
  test("MLA and Chicago use 'and'", () => {
    expect(inTextLabel(TWO, 2, "mla", 1)).toBe("Ostrander and Veeran 2");
    expect(inTextLabel(TWO, 2, "chicago", 1)).toBe("Ostrander and Veeran 2020, 2");
  });
});

test.describe("reference entries, three authors", () => {
  const ref = (style: Parameters<typeof referenceText>[1]) => referenceText(threeAuthors, style, 1);
  test("APA", () =>
    expect(ref("apa")).toBe(
      "Calloway, A. M., Mbeki, C., & Trenholm, D. (2023). Sleep regularity and attention lapses in rotating-shift workers. Journal of Shift Work Research, 14(2), 412–429.",
    ));
  test("MLA", () =>
    expect(ref("mla")).toBe(
      "Calloway, Aisha Marie, et al. “Sleep Regularity and Attention Lapses in Rotating-Shift Workers.” Journal of Shift Work Research, vol. 14, no. 2, 2023, pp. 412–429.",
    ));
  test("Chicago", () =>
    expect(ref("chicago")).toBe(
      "Calloway, Aisha Marie, Chidi Mbeki, and Dara Trenholm. 2023. “Sleep Regularity and Attention Lapses in Rotating-Shift Workers.” Journal of Shift Work Research 14 (2): 412–29.",
    ));
  test("Harvard", () =>
    expect(ref("harvard")).toBe(
      "Calloway, A.M., Mbeki, C. and Trenholm, D. (2023) ‘Sleep regularity and attention lapses in rotating-shift workers’, Journal of Shift Work Research, 14(2), pp. 412–429.",
    ));
  test("IEEE", () =>
    expect(ref("ieee")).toBe(
      "[1] A. M. Calloway, C. Mbeki, and D. Trenholm, “Sleep regularity and attention lapses in rotating-shift workers,” Journal of Shift Work Research, vol. 14, no. 2, pp. 412–429, 2023.",
    ));
  test("Vancouver", () =>
    expect(ref("vancouver")).toBe(
      "1. Calloway AM, Mbeki C, Trenholm D. Sleep regularity and attention lapses in rotating-shift workers. Journal of Shift Work Research. 2023;14(2):412-29.",
    ));
});

test.describe("reference entries, two authors", () => {
  test("APA puts a comma before the ampersand", () => {
    expect(referenceText(TWO, "apa", 1)).toContain("Ostrander, M., & Veeran, K. (2020).");
  });
  test("MLA and Chicago join with 'and'", () => {
    expect(referenceText(TWO, "mla", 1)).toMatch(/^Ostrander, Marta, and Kiran Veeran\. “/);
    expect(referenceText(TWO, "chicago", 1)).toMatch(
      /^Ostrander, Marta, and Kiran Veeran\. 2020\./,
    );
  });
  test("IEEE has no comma before 'and' for two authors", () => {
    expect(referenceText(TWO, "ieee", 1)).toContain("M. Ostrander and K. Veeran, “");
  });
});

test.describe("shortName", () => {
  test("author-date styles include the year, MLA does not", () => {
    expect(shortName(threeAuthors, "apa")).toBe("Calloway et al., 2023");
    expect(shortName(threeAuthors, "chicago")).toBe("Calloway, Mbeki, and Trenholm, 2023");
    expect(shortName(threeAuthors, "mla")).toBe("Calloway et al.");
  });
});

test.describe("referenceOrder", () => {
  const passagePaper = (id: string) => passageById(id)?.paperId;
  test("numbered styles list papers in the order first cited", () => {
    const order = referenceOrder(answer, passagePaper, papers, "ieee");
    expect(order.map((o) => [o.paper.id, o.number])).toEqual([
      ["p1", 1],
      ["p2", 2],
    ]);
  });
  test("other styles sort alphabetically but keep each paper's number", () => {
    const order = referenceOrder(answer, passagePaper, papers, "apa");
    expect(order.map((o) => o.paper.authors[0].family)).toEqual(["Calloway", "Hartigan"]);
  });
  test("only papers the answer actually cites appear", () => {
    expect(referenceOrder(answer, passagePaper, papers, "apa")).toHaveLength(2);
  });
});

test("isCitationStyle recognises the six styles and nothing else", () => {
  for (const id of ["apa", "mla", "chicago", "harvard", "ieee", "vancouver"]) {
    expect(isCitationStyle(id)).toBe(true);
  }
  expect(isCitationStyle("bluebook")).toBe(false);
  expect(isCitationStyle(null)).toBe(false);
});

// --- Missing metadata (ADR 0006): render what is known, mark gaps, never invent ----------------

const STYLE_IDS: CitationStyle[] = ["apa", "mla", "chicago", "harvard", "ieee", "vancouver"];
const noDetails: Paper = {
  ...papers[0],
  volume: undefined,
  issue: undefined,
  articlePages: undefined,
};

test.describe("references with missing volume, issue and page range", () => {
  const expected: Record<CitationStyle, string> = {
    apa: "Calloway, A. M., Mbeki, C., & Trenholm, D. (2023). Sleep regularity and attention lapses in rotating-shift workers. Journal of Shift Work Research, [volume missing]([issue missing]), [page range missing].",
    mla: "Calloway, Aisha Marie, et al. “Sleep Regularity and Attention Lapses in Rotating-Shift Workers.” Journal of Shift Work Research, vol. [volume missing], no. [issue missing], 2023, pp. [page range missing].",
    chicago:
      "Calloway, Aisha Marie, Chidi Mbeki, and Dara Trenholm. 2023. “Sleep Regularity and Attention Lapses in Rotating-Shift Workers.” Journal of Shift Work Research [volume missing] ([issue missing]): [page range missing].",
    harvard:
      "Calloway, A.M., Mbeki, C. and Trenholm, D. (2023) ‘Sleep regularity and attention lapses in rotating-shift workers’, Journal of Shift Work Research, [volume missing]([issue missing]), pp. [page range missing].",
    ieee: "[1] A. M. Calloway, C. Mbeki, and D. Trenholm, “Sleep regularity and attention lapses in rotating-shift workers,” Journal of Shift Work Research, vol. [volume missing], no. [issue missing], pp. [page range missing], 2023.",
    vancouver:
      "1. Calloway AM, Mbeki C, Trenholm D. Sleep regularity and attention lapses in rotating-shift workers. Journal of Shift Work Research. 2023;[volume missing]([issue missing]):[page range missing].",
  };
  for (const style of STYLE_IDS) {
    test(`${style}: known parts are kept and each gap is marked in place`, () => {
      expect(referenceText(noDetails, style, 1)).toBe(expected[style]);
    });
    test(`${style}: exactly the three gaps are flagged, and nothing else`, () => {
      const parts = referenceParts(noDetails, style, 1);
      expect(parts.filter((p) => p.gap).map((p) => p.text)).toEqual([
        gapText("volume"),
        gapText("issue"),
        gapText("page range"),
      ]);
      expect(parts.some((p) => p.unusable)).toBe(false);
    });
  }
});

test.describe("complete references have no gaps in any style", () => {
  for (const style of STYLE_IDS) {
    test(style, () => {
      const parts = referenceParts(threeAuthors, style, 1);
      expect(parts.some((p) => p.gap || p.unusable)).toBe(false);
      expect(referenceText(threeAuthors, style, 1)).not.toContain("missing");
    });
  }
});

test.describe("a missing journal, or only some details, is also marked", () => {
  test("missing journal is a gap, not a guess", () => {
    const text = referenceText({ ...threeAuthors, journal: undefined }, "apa", 1);
    expect(text).toContain("workers. [journal missing], 14(2), 412–429.");
  });
  test("a known volume stays while an unknown issue is marked", () => {
    const text = referenceText({ ...threeAuthors, issue: undefined }, "mla", 1);
    expect(text).toContain("vol. 14, no. [issue missing], 2023");
  });
  test("blank and whitespace-only values count as missing", () => {
    const text = referenceText({ ...threeAuthors, volume: "  ", issue: "" }, "ieee", 1);
    expect(text).toContain("vol. [volume missing], no. [issue missing]");
  });
  test("a gap is never italic, and the journal and volume still are when present", () => {
    const parts = referenceParts({ ...threeAuthors, journal: undefined }, "apa", 1);
    expect(parts.find((p) => p.gap)?.italic).toBeUndefined();
    const full = referenceParts(threeAuthors, "apa", 1);
    expect(full.filter((p) => p.italic).map((p) => p.text)).toEqual([
      "Journal of Shift Work Research",
      "14",
    ]);
  });
  test("page ranges are only shortened when there is one", () => {
    expect(referenceText({ ...threeAuthors, articlePages: undefined }, "chicago", 1)).toContain(
      "(2): [page range missing].",
    );
    expect(referenceText(threeAuthors, "vancouver", 1)).toContain("412-29");
  });
});

test.describe("a reference missing what a style cannot do without says so", () => {
  const noAuthors: Paper = { ...threeAuthors, authors: [] };
  const noYear: Paper = { ...threeAuthors, year: undefined };
  const noTitle: Paper = { ...threeAuthors, title: "  " };
  for (const style of STYLE_IDS) {
    test(`${style}: no authors, no year or no title gives one plain message`, () => {
      for (const [paper, field] of [
        [noAuthors, "author"],
        [noYear, "year"],
        [noTitle, "title"],
      ] as const) {
        const parts = referenceParts(paper, style, 1);
        expect(parts).toHaveLength(1);
        expect(parts[0].unusable).toBe(true);
        expect(parts[0].text).toContain("cannot be formatted");
        expect(parts[0].text).toContain(`Missing: ${field}.`);
        // Not a malformed entry: none of the entry's own punctuation or numbering is there.
        expect(parts[0].text).not.toContain("Journal of Shift Work Research");
      }
    });
  }
  test("several missing fields are all listed", () => {
    const text = referenceText({ ...threeAuthors, authors: [], year: undefined }, "apa", 1);
    expect(text).toContain("Missing: author, year.");
  });
  test("missingRequired says what is lacking, and nothing for a complete paper", () => {
    expect(missingRequired(noAuthors, "mla")).toEqual(["author"]);
    expect(missingRequired(threeAuthors, "mla")).toEqual([]);
    expect(missingRequired(noDetails, "apa")).toEqual([]); // volume, issue, pages degrade instead
  });
});

test.describe("labels and names never invent a year or an author", () => {
  test("a missing year is marked in short names, and in no chip", () => {
    const paper: Paper = { ...threeAuthors, year: undefined };
    expect(shortName(paper, "apa")).toBe("Calloway et al., [year missing]");
    expect(shortName(paper, "mla")).toBe("Calloway et al."); // MLA short names have no year
    for (const style of ["apa", "chicago", "harvard"] as const) {
      expect(inTextLabel(paper, 4, style, 1)).toBe(`${shortTitle(paper.title)}, p. 4`);
    }
    // MLA chips print no year, so there is no gap to avoid.
    expect(inTextLabel(paper, 4, "mla", 1)).toBe("Calloway et al. 4");
  });
  test("missing authors are marked in short names, never replaced with a guess", () => {
    const paper: Paper = { ...threeAuthors, authors: [] };
    expect(shortName(paper, "harvard")).toBe("[author missing], 2023");
    for (const style of ["apa", "mla", "chicago", "harvard"] as const) {
      expect(inTextLabel(paper, 4, style, 1)).toBe(`${shortTitle(paper.title)}, p. 4`);
    }
  });
  test("a chip with neither author nor year names the paper; numbered chips are unchanged", () => {
    const paper: Paper = {
      ...threeAuthors,
      title: "Attention Is All You Need",
      authors: [],
      year: undefined,
    };
    expect(inTextLabel(paper, 3, "apa", 1)).toBe("Attention Is All You Need, p. 3");
    expect(inTextLabel(paper, 3, "ieee", 2)).toBe("[2, p. 3]");
    expect(inTextLabel(paper, 3, "vancouver", 2)).toBe("(2, p. 3)");
    expect(referenceText(paper, "apa", 1)).toContain("Missing: author, year.");
  });
  test("with no title either, the chip keeps its gap marks", () => {
    const paper: Paper = { ...threeAuthors, title: "  ", authors: [], year: undefined };
    expect(inTextLabel(paper, 4, "apa", 1)).toBe("[author missing], [year missing], p. 4");
  });
  test("nothing like n.d. or Anonymous ever appears", () => {
    const bare: Paper = { ...threeAuthors, authors: [], year: undefined, journal: undefined };
    for (const style of STYLE_IDS) {
      const text = `${referenceText(bare, style, 1)} ${inTextLabel(bare, 1, style, 1)}`;
      expect(text).not.toMatch(/n\.d\.|anonymous|unknown/i);
    }
  });
});

test("the copied text is the displayed text: one function feeds both", () => {
  for (const style of STYLE_IDS) {
    for (const paper of [threeAuthors, noDetails, { ...threeAuthors, authors: [] }]) {
      const shown = referenceParts(paper, style, 2)
        .map((p) => p.text)
        .join("");
      expect(referenceText(paper, style, 2)).toBe(shown);
    }
  }
});

test.describe("sourceName: how the Source panel names a paper", () => {
  const full = papers[0];
  const styles: CitationStyle[] = ["apa", "mla", "chicago", "harvard", "ieee", "vancouver"];

  test("a complete paper keeps its short name in every style", () => {
    for (const style of styles) expect(sourceName(full, style)).toBe(shortName(full, style));
  });

  test("with no author, every style uses the short title, numbered ones too", () => {
    const paper: Paper = { ...full, authors: [] };
    for (const style of styles) expect(sourceName(paper, style)).toBe(shortTitle(paper.title));
  });

  test("with no year, only MLA, which prints none, keeps the author", () => {
    const paper: Paper = { ...full, year: undefined };
    for (const style of styles) {
      expect(sourceName(paper, style)).toBe(
        style === "mla" ? shortName(paper, style) : shortTitle(paper.title),
      );
    }
  });

  test("with no title either, the gap marks stay", () => {
    const paper: Paper = { ...full, authors: [], title: "" };
    expect(sourceName(paper, "apa")).toBe(shortName(paper, "apa"));
  });
});

test.describe("shortTitle: what a chip can hold", () => {
  test("a short title is kept whole, with its spacing tidied", () => {
    expect(shortTitle("  Attention Is All  You Need ")).toBe("Attention Is All You Need");
  });
  test("the part before a colon is the name", () => {
    expect(shortTitle("Ragas: Automated Evaluation of Retrieval Augmented Generation")).toBe(
      "Ragas",
    );
    expect(shortTitle(": a title that starts with a colon")).toBe(": a title that starts…");
  });
  // [title, on a citation chip, as an @-mention]
  const demo = [
    [
      "Seven Failure Points When Engineering a Retrieval Augmented Generation System",
      "Seven Failure Points…",
      "Seven Failure Points…",
    ],
    [
      "Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences",
      "Who Validates the Validators?",
      "Who Validates the Validators?",
    ],
    // Its first phrase is too long for a chip, so the chip takes whole words.
    [
      "Making Retrieval-Augmented Language Models Robust to Irrelevant Context",
      "Making Retrieval-Augmented…",
      "Making Retrieval-Augmented Language Models Robust…",
    ],
  ];
  for (const [title, chip, mention] of demo) {
    test(`a long title is cut at a whole phrase: ${mention}`, () => {
      expect(shortTitle(title)).toBe(chip);
      expect(mentionName(title)).toBe(mention);
    });
  }
  test("an @-mention has more room than a chip", () => {
    const title = "Little Red Dots are merger-compacted galaxies";
    expect(title.length).toBeLessThanOrEqual(MENTION_NAME_MAX);
    expect(mentionName(title)).toBe(title);
    expect(shortTitle(title)).toBe("Little Red Dots…");
  });
  test("a comma ends a phrase, and is dropped", () => {
    expect(shortTitle("Large Language Models, Retrieval and the Limits of What They Know")).toBe(
      "Large Language Models…",
    );
  });
  test("a spaced dash ends a phrase", () => {
    expect(shortTitle("Dense Passage Retrieval - Lessons Learned Across Many Benchmarks")).toBe(
      "Dense Passage Retrieval…",
    );
  });
  test("a phrase of one or two words is too little to name a paper", () => {
    expect(shortTitle("A Study of Neural Search for Healthcare Applications")).toBe(
      "A Study of Neural Search…",
    );
  });
  test("without a phrase to cut at, whole words, never ending on a joining word", () => {
    expect(shortTitle("Comprehensive Multidimensional Benchmarking and Evaluation")).toBe(
      "Comprehensive Multidimensional…",
    );
  });
  test("one very long word is cut at the limit", () => {
    expect(shortTitle("a".repeat(60))).toBe(`${"a".repeat(SHORT_TITLE_MAX)}…`);
  });
  test("a title of exactly the limit is not cut", () => {
    const exact = "word ".repeat(6) + "ab";
    expect(exact).toHaveLength(SHORT_TITLE_MAX);
    expect(shortTitle(exact)).toBe(exact);
  });
});

test.describe("arXiv preprints", () => {
  const preprint: Paper = {
    id: "x",
    title: "Ragas: Automated Evaluation of Retrieval Augmented Generation",
    authors: [
      { family: "Es", given: "Shahul" },
      { family: "James", given: "Jithin" },
    ],
    year: 2023,
    arxivId: "2309.15217",
    pageCount: 8,
    status: "ready",
  };
  const url = "https://doi.org/10.48550/arXiv.2309.15217";
  const title = "Ragas: Automated evaluation of retrieval augmented generation";
  const expected: Record<CitationStyle, string> = {
    apa: `Es, S., & James, J. (2023). ${title}. arXiv. ${url}`,
    mla: `Es, Shahul, and Jithin James. “${preprint.title}.” arXiv, 2023, ${url}.`,
    chicago: `Es, Shahul, and Jithin James. 2023. “${preprint.title}.” Preprint, arXiv. ${url}.`,
    harvard: `Es, S. and James, J. (2023) ‘${title}’. arXiv. Available at: ${url}.`,
    ieee: `[3] S. Es and J. James, “${title},” 2023, arXiv:2309.15217. doi: 10.48550/arXiv.2309.15217.`,
    vancouver: `3. Es S, James J. ${title} [preprint]. arXiv; 2023. Available from: ${url}`,
  };

  for (const [style, text] of Object.entries(expected) as [CitationStyle, string][]) {
    test(`${style} cites arXiv and marks nothing missing`, () => {
      expect(referenceText(preprint, style, 3)).toBe(text);
      expect(referenceParts(preprint, style, 3).some((p) => p.gap)).toBe(false);
    });
  }

  test("APA italicises the title; MLA italicises arXiv", () => {
    const italic = (style: CitationStyle) =>
      referenceParts(preprint, style, 1)
        .filter((p) => p.italic)
        .map((p) => p.text);
    expect(italic("apa")).toEqual([title]);
    expect(italic("mla")).toEqual(["arXiv"]);
  });

  test("with a journal it is a journal article, gaps and all", () => {
    const published = { ...preprint, journal: "A Journal" };
    expect(isPreprint(published)).toBe(false);
    expect(referenceText(published, "apa", 1)).toContain("A Journal, [volume missing]");
    expect(referenceText(published, "apa", 1)).not.toContain("arXiv");
  });

  test("with no arXiv ID the journal is still marked missing", () => {
    const unknown = { ...preprint, arxivId: undefined };
    expect(isPreprint(unknown)).toBe(false);
    expect(referenceText(unknown, "apa", 1)).toContain("[journal missing]");
  });

  test("without authors it still cannot be formatted", () => {
    const [only] = referenceParts({ ...preprint, authors: [] }, "apa", 1);
    expect(only.unusable).toBe(true);
  });
});
