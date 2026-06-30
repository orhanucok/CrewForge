"""Mistral Codestral provider (codestral.mistral.ai) exports."""

from __future__ import annotations

from providers.defaults import CODESTRAL_DEFAULT_BASE

from .client import CodestralProvider

__all__ = ["CODESTRAL_DEFAULT_BASE", "CodestralProvider"]
