"""One opt-in call to the real Groq with a tiny prompt. Never runs in CI.

    LITLENS_LLM_SMOKE=1 GROQ_API_KEY=... uv run pytest packages/core/tests/test_llm_smoke.py -s

Put the key in your own git-ignored .env and load it (`set -a; . ./.env; set +a`) rather than
typing it. It uses a few dozen tokens per model: it asks the first model in the chain one thing,
streams one thing, and prints the model, first-token time and tokens used.
"""

from __future__ import annotations

import os

import pytest
from pydantic import BaseModel, ConfigDict

from litlens_core.llm import GROQ_MODELS, PING, GroqProvider, LLMClient, Prompt
from litlens_core.llm.prompts import register

pytestmark = pytest.mark.skipif(
    os.environ.get("LITLENS_LLM_SMOKE") != "1" or not os.environ.get("GROQ_API_KEY"),
    reason="opt-in: set LITLENS_LLM_SMOKE=1 and GROQ_API_KEY",
)


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid")
    word: str


SHAPE = register(
    Prompt(
        id="smoke-shape",
        version="1",
        system="Answer with JSON only.",
        user='Return {{"word": "{word}"}}.',
    )
)


@pytest.fixture(scope="module")
def client() -> LLMClient:
    return LLMClient(GroqProvider(os.environ["GROQ_API_KEY"]), GROQ_MODELS)


def test_a_plain_answer_names_its_model_prompt_and_tokens(client: LLMClient) -> None:
    result = client.complete(PING, word="ok")
    print(f"\ncomplete: model={result.model} usage={result.usage} text={result.output!r}")
    assert result.output.strip() and result.prompt_version == "ping@1"
    assert result.usage.input_tokens > 0 and result.usage.output_tokens > 0


def test_streaming_reports_time_to_first_token_and_tokens(client: LLMClient) -> None:
    stream = client.stream(PING, word="ok")
    text = "".join(stream)
    assert stream.result is not None and stream.first_token_s is not None
    print(
        f"\nstream: model={stream.result.model} first token {stream.first_token_s:.2f}s "
        f"usage={stream.result.usage} text={text!r}"
    )
    assert text.strip()


def test_a_typed_answer_matches_the_schema(client: LLMClient) -> None:
    result = client.structured(SHAPE, Word, word="ok")
    print(f"\nstructured: model={result.model} usage={result.usage} output={result.output}")
    assert result.output.word
