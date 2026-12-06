"""Gemini for the author's own local iteration (D5, D24d). Never for a user, never published.

Not exported from the package and refused unless LITLENS_LOCAL_LLM=1, so a deployed API (which
never sets it, and never imports this module: a test checks) cannot reach it by accident.
"""

from __future__ import annotations

from collections.abc import Mapping

from .groq import GroqProvider

GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
SWITCH = "LITLENS_LOCAL_LLM"


def gemini_for_local_iteration(environ: Mapping[str, str]) -> GroqProvider:
    """Gemini's OpenAI-compatible endpoint through the same provider class and the same client."""
    if environ.get(SWITCH) != "1":
        raise PermissionError(f"Gemini is for local iteration only: set {SWITCH}=1 to use it.")
    key = environ.get("GEMINI_API_KEY", "")
    if not key:
        raise ValueError("GEMINI_API_KEY is not set")
    return GroqProvider(key, base_url=GEMINI_OPENAI_URL)
