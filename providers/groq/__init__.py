"""Groq Cloud (OpenAI-compat) adapter."""

from __future__ import annotations

from providers.defaults import GROQ_DEFAULT_BASE

from .client import GroqProvider

__all__ = ["GROQ_DEFAULT_BASE", "GroqProvider"]
