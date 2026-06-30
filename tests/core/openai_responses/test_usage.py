from __future__ import annotations

import pytest

from core.openai_responses import usage


def test_estimate_text_tokens_falls_back_without_encoder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Responses usage estimates must work without tiktoken cache/network access."""

    monkeypatch.setattr(usage, "_ENCODER_LOADED", True)
    monkeypatch.setattr(usage, "_ENCODER", None)

    assert usage.estimate_text_tokens("hello world from fallback") >= 1
