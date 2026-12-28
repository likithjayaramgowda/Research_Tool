"""Write packages/core/src/litlens_core/cards/vectors.py: the card phrases' vectors (owner).

The hosted `embed` function is reached through the worker, which alone holds its key (D22), the
same way the evaluation embeds its questions:

    uv run python scripts/embed_card_phrases.py

Run it again whenever a phrase in cards/phrases.py changes.
"""

from __future__ import annotations

from pathlib import Path

from litlens_core.cards.phrases import PHRASES, digest
from litlens_core.cards.schema import FIELDS

OUT = Path(__file__).resolve().parents[1] / "packages/core/src/litlens_core/cards/vectors.py"
MODEL = "supabase/gte-small"


def render(vectors: dict[str, list[float]]) -> str:
    """The text of vectors.py."""
    lines = [
        '"""The card phrases\' vectors. Written by scripts/embed_card_phrases.py: do not edit."""',
        "",
        "from __future__ import annotations",
        "",
        f"MODEL = {MODEL!r}",
        f"DIGEST = {digest()!r}",
        "",
        "# fmt: off",
        "VECTORS: dict[str, list[float]] = {",
    ]
    for name in FIELDS:
        numbers = [f"{v:.7g}" for v in vectors[name]]
        lines.append(f"    {name!r}: [")
        for start in range(0, len(numbers), 6):
            lines.append("        " + ", ".join(numbers[start : start + 6]) + ",")
        lines.append("    ],")
    lines.append("}")
    lines.append("# fmt: on")
    return "\n".join(lines) + "\n"


def main() -> int:
    from litlens_worker import app as modal_app

    with modal_app.app.run():
        found = modal_app.embed_questions.remote([PHRASES[name] for name in FIELDS])
    OUT.write_text(render(dict(zip(FIELDS, found, strict=True))))
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
