"""The five fixed search phrases a card is built from (decision 4), and their stored vectors.

The phrases never change between cards, so their vectors are computed once, by
`scripts/embed_card_phrases.py`, and shipped as constants in `vectors.py`: a card then costs no
embedding call. If a phrase is edited, `vectors.DIGEST` no longer matches and a test fails until
the script is run again.
"""

from __future__ import annotations

import hashlib

from .schema import FIELDS, Field

PHRASES: dict[Field, str] = {
    "question": "the research question, problem or aim of this paper and what it contributes",
    "method": "the method, approach or model the authors propose, build or use",
    "data": "the data, datasets, benchmarks, participants or sample used, and their size",
    "findings": "the main results and findings, what the experiments show",
    "limitations": "limitations, weaknesses or threats to validity that the authors state",
}


def digest(phrases: dict[Field, str] = PHRASES) -> str:
    """A fingerprint of the phrases in their fixed order."""
    joined = "\n".join(f"{name}={phrases[name]}" for name in FIELDS)
    return hashlib.sha256(joined.encode()).hexdigest()
