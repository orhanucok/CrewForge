"""Ollama provider package."""

from __future__ import annotations

from providers.defaults import OLLAMA_DEFAULT_BASE

from .client import OllamaProvider

__all__ = ["OLLAMA_DEFAULT_BASE", "OllamaProvider"]
