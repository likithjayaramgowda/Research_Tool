"""The Groq provider against a pretend HTTP server (no real Groq calls anywhere in CI)."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx2
import pytest

from litlens_core.llm import (
    GROQ_MODELS,
    Delta,
    Finished,
    GroqProvider,
    Message,
    ProviderRejectedError,
    ProviderUnavailableError,
    RateLimitedError,
    Request,
    Usage,
    prompts,
)
from litlens_core.llm import groq as groq_module

KEY = "gsk_test_key_do_not_leak_0123456789"


def provider(handler: Callable[[httpx2.Request], httpx2.Response]) -> GroqProvider:
    http = httpx2.Client(transport=httpx2.MockTransport(handler))
    return GroqProvider(KEY, http=http)


def ask(model: str = "openai/gpt-oss-120b", schema: dict[str, object] | None = None) -> Request:
    return Request(model, (Message("user", "hi"),), json_schema=schema, schema_name="Thing")


def ok_body(text: str = "hello") -> dict[str, object]:
    return {
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 4},
    }


def test_a_good_answer_gives_text_usage_and_limits() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json=ok_body(),
            headers={
                "x-ratelimit-remaining-requests": "998",
                "x-ratelimit-remaining-tokens": "7500",
                "x-ratelimit-reset-tokens": "2m59.56s",
                "x-ratelimit-reset-requests": "1.5s",
            },
        )

    done = provider(handler).complete(ask())
    assert (done.text, done.usage) == ("hello", Usage(11, 4))
    assert done.limits.remaining_requests == 998
    assert done.limits.remaining_tokens == 7500
    assert done.limits.reset_tokens_s == pytest.approx(179.56)
    assert done.limits.reset_requests_s == pytest.approx(1.5)


def test_the_request_carries_the_key_the_model_and_the_strict_schema() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=ok_body("{}"))

    schema: dict[str, object] = {"type": "object", "properties": {}}
    provider(handler).complete(ask(schema=schema))
    sent = seen[0]
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(sent.content)
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["reasoning_effort"] == "low"
    assert body["response_format"]["json_schema"] == {
        "name": "Thing",
        "strict": True,
        "schema": schema,
    }
    assert "stream" not in body


def test_a_model_without_a_known_reasoning_setting_is_sent_none() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=ok_body())

    provider(handler).complete(ask("qwen/qwen3.8-27b"))
    assert "reasoning_effort" not in seen[0]


def test_429_becomes_a_rate_limit_with_the_retry_after_it_gave() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            429, json={"error": {"message": "slow"}}, headers={"retry-after": "17"}
        )

    with pytest.raises(RateLimitedError) as caught:
        provider(handler).complete(ask())
    assert caught.value.retry_after == 17.0


TPD = "Rate limit reached ... on tokens per day (TPD): Limit 200000, Used 199990"
TPM = "Rate limit reached ... on tokens per minute (TPM): Limit 8000, Used 7900"


def limited(message: str | None = None, retry_after: str | None = None) -> RateLimitedError:
    headers = {} if retry_after is None else {"retry-after": retry_after}
    body = b"<html>" if message is None else json.dumps({"error": {"message": message}}).encode()
    with pytest.raises(RateLimitedError) as caught:
        provider(lambda r: httpx2.Response(429, content=body, headers=headers)).complete(ask())
    return caught.value


@pytest.mark.parametrize(
    ("retry_after", "message", "daily"),
    [
        ("3", TPD, False),  # the header comes first: it clears in seconds whatever the words say
        ("60", None, False),
        ("61", TPM, True),  # too long to call "try again in a minute"
        ("7200", TPM, True),
    ],
)
def test_429_is_classified_by_retry_after_first(
    retry_after: str, message: str | None, daily: bool
) -> None:
    error = limited(message, retry_after)
    assert (error.retry_after, error.daily) == (float(retry_after), daily)


@pytest.mark.parametrize("header", [None, "soon", "-5", "nan", "inf"])
@pytest.mark.parametrize(
    ("message", "daily"),
    [
        (TPD, True),
        ("Rate limit reached ... on requests per day (RPD): Limit 1000", True),
        (TPM, False),
        ("Rate limit reached ... on requests per minute (RPM): Limit 30", False),
    ],
)
def test_without_a_usable_header_the_message_decides(
    header: str | None, message: str, daily: bool
) -> None:
    error = limited(message, header)
    assert (error.retry_after, error.daily) == (60.0, daily)


@pytest.mark.parametrize("message", [None, "slow", ""])
def test_when_neither_can_be_read_it_is_the_daily_limit_and_a_warning_is_logged(
    message: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    assert limited(message).daily is True
    assert "treating it as daily" in caplog.text
    assert KEY not in caplog.text


def test_a_readable_429_logs_no_warning(caplog: pytest.LogCaptureFixture) -> None:
    limited(TPM)
    limited(None, "5")
    assert caplog.text == "" or "treating it as daily" not in caplog.text


@pytest.mark.parametrize("status", [500, 502, 503, 408])
def test_server_trouble_is_unavailable(status: int) -> None:
    with pytest.raises(ProviderUnavailableError):
        provider(lambda r: httpx2.Response(status)).complete(ask())


def test_a_dropped_connection_is_unavailable() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("nope")

    with pytest.raises(ProviderUnavailableError):
        provider(handler).complete(ask())


def test_a_rejection_keeps_the_providers_code_but_never_its_body_or_the_key() -> None:
    body = {"error": {"code": "json_validate_failed", "message": f"echo {KEY}"}}
    with pytest.raises(ProviderRejectedError) as caught:
        provider(lambda r: httpx2.Response(400, json=body)).complete(ask())
    assert caught.value.code == "json_validate_failed"
    assert KEY not in str(caught.value)


def test_a_key_is_required() -> None:
    with pytest.raises(ValueError):
        GroqProvider("")


def sse(*chunks: object, done: bool = True) -> bytes:
    lines = [f"data: {json.dumps(c)}\n\n" for c in chunks]
    return ("".join(lines) + ("data: [DONE]\n\n" if done else "")).encode()


def delta(text: str | None) -> dict[str, object]:
    return {"choices": [{"delta": {"content": text}}]}


def test_streaming_yields_content_deltas_and_the_final_usage() -> None:
    body = sse(
        {"choices": [{"delta": {"role": "assistant", "reasoning": "thinking..."}}]},
        delta("Hel"),
        delta("lo"),
        delta(None),
        {"choices": [], "x_groq": {"usage": {"prompt_tokens": 9, "completion_tokens": 2}}},
    )
    events = list(provider(lambda r: httpx2.Response(200, content=body)).stream(ask()))
    assert events == [Delta("Hel"), Delta("lo"), Finished(Usage(9, 2), events[-1].limits)]  # type: ignore[union-attr]


def test_the_stream_request_asks_for_streaming() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, content=sse(delta("x")))

    list(provider(handler).stream(ask()))
    assert seen[0]["stream"] is True


def test_a_limit_on_a_stream_is_raised_before_any_text() -> None:
    p = provider(lambda r: httpx2.Response(429, headers={"retry-after": "4"}))
    with pytest.raises(RateLimitedError):
        next(iter(p.stream(ask())))


def test_a_stream_that_drops_is_unavailable() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow")

    with pytest.raises(ProviderUnavailableError):
        list(provider(handler).stream(ask()))


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("7.66s", 7.66), ("2m59.56s", 179.56), ("1h2m3s", 3723.0), ("120ms", 0.12), ("1m", 60.0)],
)
def test_reset_times_are_read(text: str, seconds: float) -> None:
    assert groq_module.parse_duration(text) == pytest.approx(seconds)


@pytest.mark.parametrize("text", ["", None, "soon", "5", "5x"])
def test_unreadable_reset_times_are_none(text: str | None) -> None:
    assert groq_module.parse_duration(text) is None


def test_one_http_client_is_shared_and_reused() -> None:
    assert groq_module.shared_client() is groq_module.shared_client()


def test_the_chain_names_the_models_that_exist_best_first() -> None:
    assert GROQ_MODELS == ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")


def test_httpx_is_aliased_to_httpx2_so_tracing_can_see_our_calls() -> None:
    import importlib

    httpx = importlib.import_module("httpx")
    assert getattr(httpx, "Client") is httpx2.Client  # noqa: B009


def test_registering_a_prompt_twice_is_refused_and_stamps_are_unique() -> None:
    stamps = [p.stamp for p in prompts.all_prompts()]
    assert len(stamps) == len(set(stamps))
    with pytest.raises(ValueError):
        prompts.register(prompts.PING)
    assert prompts.get("ping@1") is prompts.PING
