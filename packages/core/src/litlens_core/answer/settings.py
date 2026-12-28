"""The numbers that shape a question's answer, in one place (D34).

They are settings, not constants buried in code, because slice 2.5 tunes them against the golden
questions: the minimum similarity on the 20 unanswerable ones, and the number of chunks by
comparing 5 against 10. The API reads overrides from the environment (see `from_environ`), so a
tuning run needs no code change.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

#: Questions are short. The embedder takes at most 600 characters from a student's own token and
#: the model reads 512 tokens at most; 500 characters is about 125 tokens, well under both.
MAX_QUESTION_CHARS = 500

#: Refuse without calling the AI when the best chunk's meaning similarity (1 = same meaning) is
#: below this. Set from the golden set (slice 2.5, evals/results): 0.85 wrongly refused one
#: answerable question (similarity 0.843); 0.84 refuses none of the 40 and still stops all four
#: off-topic ones. The two near-misses it newly lets through were refused by the model.
DEFAULT_MIN_SIMILARITY = 0.84

#: How many chunks go to the AI (D34: top 10; 2.5 compares 5 against 10).
DEFAULT_TOP_N = 10

#: How many results each of the two searches contributes before they are fused.
DEFAULT_CANDIDATES = 20

#: The most papers one question can name with @ (D37). Five keeps two passages each.
MAX_MENTIONED_PAPERS = 5

#: What each search contributes when two or more papers are named. The two searches' lists are
#: shared by the named papers, so with only 20 places each, one paper's wording can take all of
#: them and leave another with nothing to rank, whatever its quota. The explainer's rule: the
#: pool grows, the quota stays (ADR 0024).
MENTION_CANDIDATES = 200

#: The pool for the look-up of each named paper's closest passage: more than five papers hold.
NEAREST_CANDIDATES = 5_000

#: Reciprocal Rank Fusion's constant (D34).
DEFAULT_RRF_K = 60

#: The most the model may write, thinking included. A question should stay near 5.5K tokens in
#: all: about 4.7K in (ten ~370-token chunks and the instructions) and up to this out. One request
#: can never reach Groq's 8K a minute (decision log, capacity estimates).
MAX_OUTPUT_TOKENS = 800

#: The most source text sent, in characters (about 4 characters a token, so roughly 4.5K tokens).
#: A chunk is at most 510 tokens by construction, so ten fit; this only guards against a change
#: to the chunker silently making every question cost more.
MAX_SOURCE_CHARS = 18_000


#: Places per paper when two or more papers are named, by how many are named (EXPERIMENT). Two
#: papers get 8 each, so a comparison reads 16 passages; more papers share about 15. Measured on
#: the tuning half: 8 reaches the passages ranked 7th within their paper, 5 and 6 do not.
MENTION_PLACES = {2: 8, 3: 5, 4: 4, 5: 3}


def places_per_paper(top_n: int, papers: int) -> int | None:
    """How many passages each named paper gets.

    None with fewer than two papers, where there is nothing to split. At the usual top 10 the
    table above decides (never more than 16 in all); with a smaller top-N, as the evals try, the
    places split evenly (D37): what does not divide is left unused rather than given to one side.
    """
    if papers < 2:
        return None
    if top_n >= DEFAULT_TOP_N and papers in MENTION_PLACES:
        return MENTION_PLACES[papers]
    return max(1, top_n // papers)


#: The most source text sent for a comparison, in characters (EXPERIMENT). Sixteen passages run to
#: 18,000-29,000 characters, so the usual cap of 18,000 cut off the very passages the extra places
#: were added for. 24,000 keeps them and, at the highest tokens-per-character seen (0.25), the
#: largest of the eight comparison questions is about 7.0K in plus 0.8K out, inside Groq's 8K a
#: minute (qwen: 7K input).
MENTION_SOURCE_CHARS = 24_000


def places_in_all(top_n: int, papers: int) -> int:
    """The total number of passages one question reads: `top_n`, or more for a comparison."""
    each = places_per_paper(top_n, papers)
    if each is None or top_n < DEFAULT_TOP_N:
        return top_n
    return max(top_n, each * papers)


MIN_SIMILARITY_ENV = "LITLENS_MIN_SIMILARITY"
TOP_N_ENV = "LITLENS_TOP_N"


@dataclass(frozen=True)
class AnswerSettings:
    min_similarity: float = DEFAULT_MIN_SIMILARITY
    top_n: int = DEFAULT_TOP_N
    candidates: int = DEFAULT_CANDIDATES
    rrf_k: int = DEFAULT_RRF_K
    max_output_tokens: int = MAX_OUTPUT_TOKENS
    max_source_chars: int = MAX_SOURCE_CHARS

    def __post_init__(self) -> None:
        if not 0.0 <= self.min_similarity <= 1.0:
            raise ValueError("min_similarity must be between 0 and 1")
        if not 1 <= self.top_n <= self.candidates * 2:
            raise ValueError("top_n must be at least 1 and at most twice the candidates")
        if self.max_output_tokens < 100:
            raise ValueError("max_output_tokens is too small to hold an answer")

    @classmethod
    def from_environ(cls, environ: Mapping[str, str] | None = None) -> AnswerSettings:
        """The defaults, with LITLENS_MIN_SIMILARITY and LITLENS_TOP_N applied when set.

        A value that is set but unusable raises, rather than quietly using the default: a typo in
        a tuning run must not look like a result.
        """
        source = os.environ if environ is None else environ
        found: dict[str, float | int] = {}
        if source.get(MIN_SIMILARITY_ENV, "") != "":
            found["min_similarity"] = float(source[MIN_SIMILARITY_ENV])
        if source.get(TOP_N_ENV, "") != "":
            found["top_n"] = int(source[TOP_N_ENV])
        return cls(**found)  # type: ignore[arg-type]


def source_chars_for(top_n: int, max_chars: int, papers: int) -> int:
    """The source-text cap for a question naming `papers` papers: raised when it reads more than
    `top_n` passages, otherwise the usual cap."""
    if places_in_all(top_n, papers) > top_n:
        return max(max_chars, MENTION_SOURCE_CHARS)
    return max_chars
