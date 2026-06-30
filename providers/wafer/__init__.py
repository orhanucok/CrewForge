"""Wafer provider exports."""

from __future__ import annotations

from providers.defaults import WAFER_DEFAULT_BASE

from .client import WaferProvider

__all__ = [
    "WAFER_DEFAULT_BASE",
    "WaferProvider",
]
