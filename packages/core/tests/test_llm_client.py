"""The model client with a scripted provider: fallback, back-off, streaming, schemas, stamps."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from fake_llm import FakeClock, FakeProvider
from pydantic import BaseModel, ConfigDict

from litlens_core.llm import (
    PING,
    AllUnavailableError,
    Completion,
    InvalidOutputError,
    Limits,
    LLMClient,
    LLMError,
    ProviderExhaustedError,
    ProviderRejectedError,
    ProviderUnavailableError,
    RateLimitedError,
    Request,
    Usage,
)

A, B, C = "model-a", "model-b", "model-c"


def make(
    script: dict[str, list[str | Exception]], **kwargs: object
) -> tuple[LLMClient, FakeProvider, FakeClock]:
    provider = FakeProvider(script)
    clock = FakeClock()
    models = [m for m in (A, B, C) if m in script]
    return LLMClient(provider, models, sleep=clock.sleep, clock=clock), provider, clock


def models_asked(provider: FakeProvider) -> list[str]:
    return [r.model for r in provider.seen]


# ── fallback ────────────────────────────────────────────────────────────────────────────────
def test_the_first_model_answers_when_it_can() -> None:
    client, provider, _ = make({A: ["ok"], B: ["other"]})
    result = client.complete(PING, word="ok")
    assert (result.output, result.model) == ("ok", A)
    assert models_asked(provider) == [A]


def test_a_rate_limited_model_hands_over_to_the_next() -> None:
    client, provider, _ = make({A: [RateLimitedError(40)], B: ["from b"]})
    result = client.complete(PING, word="x")
    assert (result.output, result.model) == ("from b", B)
    assert models_asked(provider) == [A, B]


def test_a_model_that_refused_is_not_asked_again_until_its_wait_is_over() -> None:
    client, provider, clock = make({A: [RateLimitedError(40), "a again"], B: ["b"]})
    client.complete(PING, word="x")
    client.complete(PING, word="x")  # A still aside: straight to B
    assert models_asked(provider) == [A, B, B]
    clock.now += 41
    assert client.complete(PING, word="x").model == A


def test_exhaustion_is_daily_only_when_every_model_is_out_for_the_day() -> None:
    client, _, _ = make(
        {
            A: [RateLimitedError(600, daily=True)],
            B: [RateLimitedError(900, daily=True)],
            C: [RateLimitedError(300, daily=True)],
        }
    )
    with pytest.raises(ProviderExhaustedError) as caught:
        client.complete(PING, word="x")
    assert caught.value.daily is True

    # One model is only past a per-minute limit: waiting a minute helps, so it is not "daily".
    client, _, _ = make(
        {
            A: [RateLimitedError(600, daily=True)],
            B: [RateLimitedError(900, daily=True)],
            C: [RateLimitedError(45)],
        }
    )
    with pytest.raises(ProviderExhaustedError) as caught:
        client.complete(PING, word="x")
    assert caught.value.daily is False


def test_all_models_limited_with_a_long_wait_refuses_without_sleeping() -> None:
    client, _, clock = make(
        {A: [RateLimitedError(600)], B: [RateLimitedError(900)], C: [RateLimitedError(300)]}
    )
    with pytest.raises(ProviderExhaustedError) as caught:
        client.complete(PING, word="x")
    assert caught.value.retry_after == pytest.approx(300)
    assert clock.slept == []  # never made a student wait minutes on a spinner


def test_a_short_limit_is_waited_out_once_then_the_call_goes_through() -> None:
    client, provider, clock = make({A: [RateLimitedError(1.5), "a back"], B: [RateLimitedError(2)]})
    result = client.complete(PING, word="x")
    assert result.model == A
    assert clock.slept == [pytest.approx(1.5)]
    assert models_asked(provider) == [A, B, A]


def test_the_wait_happens_once_per_call_not_in_a_loop() -> None:
    always = RateLimitedError(1.0)
    client, provider, clock = make({A: [always], B: [always]})
    with pytest.raises(ProviderExhaustedError):
        client.complete(PING, word="x")
    assert len(clock.slept) == 1
    assert len(provider.seen) == 4  # two models, before and after the single pause


@dataclass
class SlowProvider(FakeProvider):
    """Calls to `slow` take time, so another model's pause can end while one is being asked."""

    clock: FakeClock = field(default_factory=FakeClock)
    slow: str = B
    seconds: float = 6.0

    def complete(self, request: Request) -> Completion:
        if request.model == self.slow:
            self.clock.now += self.seconds
        return super().complete(request)


def test_a_pause_that_ended_meanwhile_does_not_use_up_the_one_wait() -> None:
    # Seen with real 429s (2026-12-08): the wait was spent on 0 s and the question refused.
    clock = FakeClock()
    script: dict[str, list[str | Exception]] = {
        A: [RateLimitedError(5), RateLimitedError(9), "answered"],
        B: [RateLimitedError(30)],
    }
    provider = SlowProvider(script, clock=clock)
    client = LLMClient(provider, [A, B], sleep=clock.sleep, clock=clock)
    assert client.complete(PING, word="x").output == "answered"
    assert clock.slept == [pytest.approx(9)]


def test_models_that_keep_asking_for_no_wait_are_not_asked_for_ever() -> None:
    now = RateLimitedError(0.0)
    client, provider, clock = make({A: [now], B: [now]})
    with pytest.raises(ProviderExhaustedError):
        client.complete(PING, word="x")
    # The first pass, one free pass per model, and one after the single (empty) wait.
    assert len(provider.seen) == 8 and clock.slept == [0.0]


def test_an_outage_moves_on_and_a_total_outage_is_not_called_quota() -> None:
    client, _, _ = make({A: [ProviderUnavailableError("503")], B: [ProviderUnavailableError("x")]})
    with pytest.raises(AllUnavailableError):
        client.complete(PING, word="x")


def test_a_mix_of_quota_and_outage_is_reported_as_exhausted() -> None:
    client, _, _ = make({A: [RateLimitedError(600)], B: [ProviderUnavailableError("x")]})
    with pytest.raises(ProviderExhaustedError):
        client.complete(PING, word="x")


def test_a_rejected_request_is_not_retried_on_another_model() -> None:
    client, provider, _ = make({A: [ProviderRejectedError(400, "bad")], B: ["b"]})
    with pytest.raises(ProviderRejectedError):
        client.complete(PING, word="x")
    assert models_asked(provider) == [A]


def test_headers_that_say_nearly_out_put_the_model_aside_before_it_refuses() -> None:
    client, provider, _ = make({A: ["a"], B: ["b"]})
    provider.limits = Limits(remaining_tokens=100, reset_tokens_s=20.0)
    client.complete(PING, word="x")
    provider.limits = Limits()
    assert client.complete(PING, word="x").model == B


def test_headers_that_say_no_requests_left_put_the_model_aside_for_the_reset_time() -> None:
    client, provider, clock = make({A: ["a"], B: ["b"]})
    provider.limits = Limits(remaining_requests=0, reset_requests_s=30.0)
    client.complete(PING, word="x")
    provider.limits = Limits()
    assert client.complete(PING, word="x").model == B
    clock.now += 31
    assert client.complete(PING, word="x").model == A


def test_plenty_left_changes_nothing() -> None:
    client, provider, _ = make({A: ["a"], B: ["b"]})
    provider.limits = Limits(remaining_tokens=7000, remaining_requests=900, reset_tokens_s=5)
    client.complete(PING, word="x")
    assert client.complete(PING, word="x").model == A


def test_an_empty_chain_is_refused_when_the_client_is_built() -> None:
    with pytest.raises(ValueError):
        LLMClient(FakeProvider({}), [])


# ── stamps and usage ────────────────────────────────────────────────────────────────────────
def test_every_result_names_its_model_and_prompt_version_and_usage() -> None:
    client, provider, _ = make({A: ["ok"]})
    provider.usage = Usage(123, 45)
    result = client.complete(PING, word="ok")
    assert (result.model, result.prompt_version, result.usage) == (A, "ping@1", Usage(123, 45))


def test_the_prompt_text_comes_from_the_registered_prompt() -> None:
    client, provider, _ = make({A: ["ok"]})
    client.complete(PING, word="banana")
    texts = [m.content for m in provider.seen[0].messages]
    assert texts[-1] == "Reply with the word: banana"


def test_a_prompt_with_a_missing_variable_fails_loudly() -> None:
    client, _, _ = make({A: ["ok"]})
    with pytest.raises(KeyError):
        client.complete(PING)


# ── streaming ───────────────────────────────────────────────────────────────────────────────
def test_streaming_yields_pieces_in_order_and_then_the_stamped_result() -> None:
    client, _, _ = make({A: ["the quick fox"]})
    stream = client.stream(PING, word="x")
    assert stream.result is None
    assert list(stream) == ["the ", "quick ", "fox "]
    assert stream.result is not None
    assert (stream.result.output, stream.result.model, stream.result.prompt_version) == (
        "the quick fox ",
        A,
        "ping@1",
    )
    assert stream.result.usage == Usage(10, 5)
    assert stream.first_token_s is not None


def test_a_stream_passes_its_output_cap_to_every_model_it_tries() -> None:
    client, provider, _ = make({A: [RateLimitedError(60)], B: ["from b"]})
    assert "".join(client.stream(PING, max_tokens=321, word="x")) == "from b "
    assert [r.max_tokens for r in provider.seen] == [321, 321]


def test_a_stream_without_a_cap_sends_none() -> None:
    client, provider, _ = make({A: ["ok"]})
    list(client.stream(PING, word="x"))
    assert provider.seen[0].max_tokens is None


def test_a_limit_before_the_first_word_is_invisible_to_the_reader() -> None:
    client, provider, _ = make({A: [RateLimitedError(60)], B: ["from b"]})
    stream = client.stream(PING, word="x")
    assert "".join(stream) == "from b "
    assert stream.result is not None and stream.result.model == B
    assert models_asked(provider) == [A, B]


def test_streaming_with_every_model_limited_raises_the_honest_error() -> None:
    client, _, _ = make({A: [RateLimitedError(600)], B: [RateLimitedError(600)]})
    with pytest.raises(ProviderExhaustedError):
        list(client.stream(PING, word="x"))


def test_a_stream_that_breaks_midway_is_an_error_not_a_silent_cut() -> None:
    class Dropping:
        def complete(self, request: object) -> object:
            raise NotImplementedError

        def stream(self, request: object) -> object:
            from litlens_core.llm import Delta

            yield Delta("one ")
            raise ProviderUnavailableError("dropped")

    clock = FakeClock()
    cut = LLMClient(Dropping(), [A], sleep=clock.sleep, clock=clock)  # type: ignore[arg-type]
    pieces: list[str] = []
    with pytest.raises(LLMError):
        for piece in cut.stream(PING, word="x"):
            pieces.append(piece)
    assert pieces == ["one "]


# ── structured output ───────────────────────────────────────────────────────────────────────
class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    score: int


def test_a_valid_answer_comes_back_as_the_model_class() -> None:
    client, provider, _ = make({A: ['{"label": "ok", "score": 3}']})
    result = client.structured(PING, Verdict, word="x")
    assert result.output == Verdict(label="ok", score=3)
    assert result.prompt_version == "ping@1"
    sent = provider.seen[0]
    assert sent.json_schema is not None and sent.json_schema["additionalProperties"] is False
    assert sent.schema_name == "Verdict"


def test_an_invalid_answer_is_retried_once_with_the_problem_pointed_out() -> None:
    client, provider, _ = make({A: ["not json", '{"label": "ok", "score": 1}']})
    result = client.structured(PING, Verdict, word="x")
    assert result.output.score == 1
    assert len(provider.seen) == 2
    retry = provider.seen[1].messages
    assert retry[-2].role == "assistant" and retry[-2].content == "not json"
    assert "did not match" in retry[-1].content


def test_two_invalid_answers_in_a_row_are_a_clear_error_not_a_third_try() -> None:
    client, provider, _ = make({A: ['{"label": 5}']})
    with pytest.raises(InvalidOutputError):
        client.structured(PING, Verdict, word="x")
    assert len(provider.seen) == 2


def test_tokens_of_the_failed_attempt_still_count() -> None:
    client, provider, _ = make({A: ["bad", '{"label": "ok", "score": 1}']})
    provider.usage = Usage(100, 20)
    assert client.structured(PING, Verdict, word="x").usage == Usage(200, 40)


def test_the_providers_own_schema_failure_counts_as_invalid_output() -> None:
    client, provider, _ = make(
        {A: [ProviderRejectedError(400, "json_validate_failed"), '{"label": "a", "score": 2}']}
    )
    assert client.structured(PING, Verdict, word="x").output.score == 2
    assert len(provider.seen) == 2


def test_other_rejections_are_not_mistaken_for_schema_trouble() -> None:
    client, _, _ = make({A: [ProviderRejectedError(401, "invalid_api_key")]})
    with pytest.raises(ProviderRejectedError):
        client.structured(PING, Verdict, word="x")


def test_structured_answers_can_cap_what_the_model_writes() -> None:
    client, provider, _ = make({A: ['{"label": "a", "score": 1}']})
    client.structured(PING, Verdict, max_tokens=321, word="x")
    client.structured(PING, Verdict, word="x")
    assert [r.max_tokens for r in provider.seen] == [321, None]


def test_structured_answers_also_fall_back_across_models() -> None:
    client, _, _ = make({A: [RateLimitedError(60)], B: ['{"label": "b", "score": 9}']})
    result = client.structured(PING, Verdict, word="x")
    assert (result.model, result.output.score) == (B, 9)


# ── waiting for a busy model (D36) ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(("wait", "waits"), [(20.0, True), (20.5, False)])
def test_a_busy_wait_of_twenty_seconds_or_less_is_waited_out(wait: float, waits: bool) -> None:
    client, _, clock = make({A: [RateLimitedError(wait), "back"]})
    if waits:
        assert client.complete(PING, word="x").output == "back"
        assert clock.slept == [pytest.approx(wait)]
    else:
        with pytest.raises(ProviderExhaustedError):
            client.complete(PING, word="x")
        assert clock.slept == []


def test_a_days_limit_is_never_waited_for() -> None:
    client, _, clock = make({A: [RateLimitedError(5, daily=True), "back"]})
    with pytest.raises(ProviderExhaustedError) as caught:
        client.complete(PING, word="x")
    assert caught.value.daily is True and clock.slept == []


def test_the_shortest_busy_model_sets_the_wait_not_a_daily_or_a_down_one() -> None:
    client, _, clock = make(
        {
            A: [RateLimitedError(1, daily=True)],
            B: [ProviderUnavailableError("503")],
            C: [RateLimitedError(8), "c back"],
        }
    )
    assert client.complete(PING, word="x").model == C
    assert clock.slept == [pytest.approx(8)]


def test_a_total_outage_is_not_waited_for() -> None:
    client, _, clock = make({A: [ProviderUnavailableError("503")]})
    with pytest.raises(AllUnavailableError):
        client.complete(PING, word="x")
    assert clock.slept == []


@pytest.mark.parametrize(("reset", "daily"), [(7200.0, True), (30.0, False)])
def test_headers_with_no_requests_left_for_long_count_as_out_for_the_day(
    reset: float, daily: bool
) -> None:
    client, provider, clock = make({A: ["a"]})
    provider.limits = Limits(remaining_requests=0, reset_requests_s=reset)
    client.complete(PING, word="x")
    with pytest.raises(ProviderExhaustedError) as caught:
        client.complete(PING, word="x")
    assert caught.value.daily is daily and clock.slept == []
