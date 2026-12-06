"""What can go wrong with a language-model call, in terms the rest of the app can act on.

None of these carries a provider's raw answer or a key: the API turns them into the same honest,
plain refusals a spent allowance gets (D24c, open item 8).
"""

from __future__ import annotations


class LLMError(Exception):
    """Base class: anything that stopped a model call."""


class RateLimitedError(LLMError):
    """The provider refused this call because a limit was reached (HTTP 429)."""

    def __init__(self, retry_after: float) -> None:
        super().__init__(f"rate limited, retry after {retry_after:.1f}s")
        self.retry_after = retry_after


class ProviderUnavailableError(LLMError):
    """The provider did not answer usefully: a network error, a timeout or a 5xx."""


class ProviderRejectedError(LLMError):
    """The provider refused the request itself (a 4xx that is not a rate limit)."""

    def __init__(self, status: int, code: str = "") -> None:
        super().__init__(f"provider rejected the request: {status} {code}".strip())
        self.status = status
        self.code = code


class ProviderExhaustedError(LLMError):
    """Every model in the chain is out of quota right now. Not a bug: say so plainly."""

    def __init__(self, retry_after: float) -> None:
        super().__init__("every model in the chain is rate limited")
        self.retry_after = retry_after


class AllUnavailableError(LLMError):
    """Every model in the chain failed for reasons other than quota."""


class InvalidOutputError(LLMError):
    """The model's answer did not match the requested schema, even after one retry."""
