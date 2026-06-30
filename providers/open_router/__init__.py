"""OpenRouter provider - Anthropic-compatible native transport."""

from __future__ import annotations

from providers.defaults import OPENROUTER_DEFAULT_BASE

from .client import OpenRouterProvider

__all__ = ["OPENROUTER_DEFAULT_BASE", "OpenRouterProvider"]
