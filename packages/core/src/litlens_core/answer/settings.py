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

#: The most source text sent, in characters (about 4 characters a token). Ten chunks do NOT always
#: fit: a chunk is at most 510 tokens, so ten can pass 20,000 characters, and `fit_sources` then
#: drops the lowest-ranked ones. Measured 2026-12-28 over the 60 golden and 19 published questions
#: (today's search, top 10): the largest ten ran to 20,558 characters, and at 18,000 two published
#: questions lost 1 and 2 passages (none cited, none gold). 21,000 fits all of them; the largest
#: prompt is then about 5.8K tokens in at 0.25 tokens a character, plus up to 800 out, inside
#: Groq's 8K a minute and qwen's 7K input. The API logs a count whenever the cap still drops one.
MAX_SOURCE_CHARS = 21_000


def places_per_paper(top_n: int, papers: int) -> int | None:
    """How many passages each named paper gets: the places split evenly (D37).

    None with fewer than two papers, where there is nothing to split. With 10 places: 2 papers
    get 5 each, 3 get 3, 4 and 5 get 2. What does not divide evenly is left unused rather than
    given to one side of a comparison.
    """
    if papers < 2:
        return None
    return max(1, top_n // papers)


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
