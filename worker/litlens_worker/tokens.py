"""Counting tokens exactly as the embedder does.

`data/gte-small-tokenizer.json` is `tokenizer.json` from huggingface.co/Supabase/gte-small (MIT),
revision 93b36ff09519291b77d6000d2e86bd8565378086, fetched 2026-12-04: the model Supabase's edge
runtime embeds with. It is committed so tests, local runs and Modal count identically and
offline.

The file ships with truncation and padding to 128 tokens switched on. Both are turned off here:
left on, every long text would count as 128.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from tokenizers import Tokenizer

TOKENIZER_FILE = Path(__file__).parent / "data" / "gte-small-tokenizer.json"


@lru_cache(maxsize=1)
def tokenizer() -> Tokenizer:
    loaded = Tokenizer.from_file(str(TOKENIZER_FILE))
    loaded.no_truncation()
    loaded.no_padding()
    return loaded


def count_tokens(text: str) -> int:
    """Tokens in `text`, without the [CLS] and [SEP] the model adds."""
    return len(tokenizer().encode(text, add_special_tokens=False).ids)
