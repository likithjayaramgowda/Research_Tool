"""Which passages to read for stated gaps, and the fixed search words (slice 3.3).

Authors put limitations and future work under a few headings; those passages are read first
(`gap_chunk_ids`), then the two fixed search phrases fill what is left. The phrases are fixed, so
no embedding call is made: their meaning side is the card's stored vector for limitations, and
the words side is what differs.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from litlens_core.cards.select import is_limitation_heading

#: The fixed search phrases for stated gaps. Their vector is the card's limitations vector.
LIMITATION_PHRASE = "limitations of this study that the authors state, threats to validity"
FUTURE_PHRASE = "future work, open questions and what remains to be done, as the authors say"
PHRASES: tuple[str, ...] = (LIMITATION_PHRASE, FUTURE_PHRASE)

_DISCUSSION = re.compile(r"\b(?:discussion|conclusions?|concluding|summary\s+and)\b", re.IGNORECASE)

#: At most this many passages are taken by heading in each group.
MAX_NAMED = 2
MAX_DISCUSSION = 2


def is_discussion_heading(section: str | None) -> bool:
    return bool(section and _DISCUSSION.search(section))


def gap_chunk_ids(outline: Sequence[tuple[str, int, str | None]]) -> list[str]:
    """Passages under headings where authors state gaps, in the order to read them: limitations
    and future work first, then discussion and conclusion. `outline` rows are (chunk id, ordinal,
    heading). A passage appears once."""
    ordered = sorted(outline, key=lambda row: row[1])
    named = [row[0] for row in ordered if is_limitation_heading(row[2])][:MAX_NAMED]
    later = [
        row[0]
        for row in ordered
        if is_discussion_heading(row[2]) and not is_limitation_heading(row[2])
    ]
    # The end of a conclusion is where "in future work we will" tends to be: take the last ones.
    return list(dict.fromkeys([*named, *later[-MAX_DISCUSSION:]]))
