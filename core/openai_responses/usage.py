"""Usage helpers for OpenAI Responses payloads."""

from __future__ import annotations

from typing import Protocol

from loguru import logger

_DISALLOWED_SPECIAL: tuple[str, ...] = ()


class _TokenEncoder(Protocol):
    def encode(
        self, text: str, *, disallowed_special: tuple[str, ...]
    ) -> list[int]: ...


_ENCODER: _TokenEncoder | None = None
_ENCODER_LOADED = False


def _load_encoder() -> _TokenEncoder | None:
    global _ENCODER, _ENCODER_LOADED
    if _ENCODER_LOADED:
        return _ENCODER

    _ENCODER_LOADED = True
    try:
        import tiktoken

        _ENCODER = tiktoken.get_encoding("cl100k_base")
    except Exception as exc:
        logger.debug(
            "Responses token encoder unavailable; using fallback. exc_type={}",
            type(exc).__name__,
        )
        _ENCODER = None
    return _ENCODER


def estimate_text_tokens(text: str) -> int:
    """Return a best-effort token estimate for Responses usage details."""
    if not text:
        return 0
    encoder = _load_encoder()
    if encoder is not None:
        try:
            return len(encoder.encode(text, disallowed_special=_DISALLOWED_SPECIAL))
        except Exception as exc:
            logger.debug(
                "Responses token encode fallback exc_type={}", type(exc).__name__
            )
    return max(1, len(text) // 4)
