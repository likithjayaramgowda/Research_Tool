"""What can go wrong with a language-model call, in terms the rest of the app can act on.

None of these carries a provider's raw answer or a key: the API turns them into the same honest,
plain refusals a spent allowance gets (D24c, open item 8).
"""

from __future__ import annotations


class LLMError(Exception):
    """Base class: anything that stopped a model call."""


class RateLimitedError(LLMError):
    """The provider refused this call because a limit was reached (HTTP 429).

    `daily` is True when the provider said it was a per-day limit (it clears when the day
    rolls over, not in seconds); a per-minute limit is the common, short case.
    """

    def __init__(self, retry_after: float, daily: bool = False) -> None:
        super().__init__(f"rate limited, retry after {retry_after:.1f}s")
        self.retry_after = retry_after
        self.daily = daily


class ProviderUnavailableError(LLMError):
    """The provider did not answer usefully: a network error, a timeout or a 5xx."""


class ProviderRejectedError(LLMError):
    """The provider refused the request itself (a 4xx that is not a rate limit)."""

    def __init__(self, status: int, code: str = "") -> None:
        super().__init__(f"provider rejected the request: {status} {code}".strip())
        self.status = status
        self.code = code


class ProviderExhaustedError(LLMError):
    """Every model in the chain is out of quota right now. Not a bug: say so plainly.

    `daily` is True only when EVERY model is out for a per-day limit. If even one is only past a
    per-minute limit, waiting a minute helps, and the student is told so.
    """

    def __init__(self, retry_after: float, daily: bool = False) -> None:
        super().__init__("every model in the chain is rate limited")
        self.retry_after = retry_after
        self.daily = daily


class AllUnavailableError(LLMError):
    """Every model in the chain failed for reasons other than quota."""


class InvalidOutputError(LLMError):
    """The model's answer did not match the requested schema, even after one retry."""
