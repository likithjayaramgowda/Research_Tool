"""LitLens's language-model client (ADR 0018). Provider-agnostic; Groq is the user-facing one."""

from .client import LLMClient, TextStream
from .errors import (
    AllUnavailableError,
    InvalidOutputError,
    LLMError,
    ProviderExhaustedError,
    ProviderRejectedError,
    ProviderUnavailableError,
    RateLimitedError,
)
from .groq import GROQ_MODELS, GroqProvider
from .prompts import PING, Prompt
from .types import Completion, Delta, Finished, Limits, LLMResult, Message, Provider, Request, Usage

__all__ = [
    "GROQ_MODELS",
    "PING",
    "AllUnavailableError",
    "Completion",
    "Delta",
    "Finished",
    "GroqProvider",
    "InvalidOutputError",
    "LLMClient",
    "LLMError",
    "LLMResult",
    "Limits",
    "Message",
    "Prompt",
    "Provider",
    "ProviderExhaustedError",
    "ProviderRejectedError",
    "ProviderUnavailableError",
    "RateLimitedError",
    "Request",
    "TextStream",
    "Usage",
]
