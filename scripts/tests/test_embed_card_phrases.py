"""The script that writes the card phrases' vectors: what it writes is valid and complete."""

from __future__ import annotations

import ast
from typing import Any

import embed_card_phrases as script

from litlens_core.cards.phrases import digest
from litlens_core.cards.schema import FIELDS


def test_the_written_module_holds_the_model_the_digest_and_every_vector() -> None:
    vectors = {name: [0.5 + n / 1000 for n in range(384)] for name in FIELDS}
    text = script.render(vectors)
    tree = ast.parse(text)  # valid Python
    values: dict[str, Any] = {}
    exec(compile(tree, "vectors.py", "exec"), values)  # noqa: S102
    assert values["MODEL"] == script.MODEL and values["DIGEST"] == digest()
    assert list(values["VECTORS"]) == list(FIELDS)
    assert values["VECTORS"]["data"] == [float(f"{v:.7g}") for v in vectors["data"]]
    assert max(len(line) for line in text.splitlines()) <= 100
