"""Existing-provider LLM adapter for Crew Mode agents."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from importlib import import_module
from typing import Any

from core.crew.safety import redact_secrets
from core.openai_responses.anthropic_sse import iter_sse_events

TokenCounter = Callable[[list[Any], str | list[Any] | None, list[Any] | None], int]
ProviderGetter = Callable[[str], Any]


async def call_crew_llm(
    model_slug: str,
    messages: list[dict[str, object]],
    agent_name: str,
    *,
    settings: Any,
    provider_getter: ProviderGetter,
    token_counter: TokenCounter,
) -> dict[str, object]:
    """Call one Crew agent through the repository's existing provider router."""

    usage = {"input_tokens": -1, "output_tokens": -1}
    raw_events: list[dict[str, object]] = []
    text_parts: list[str] = []

    try:
        messages_request = import_module("api.models.anthropic").MessagesRequest
        model_router = import_module("api.model_router").ModelRouter
        request = messages_request.model_validate(
            {
                "model": model_slug,
                "messages": messages,
                "max_tokens": 2048,
                "stream": True,
            }
        )
        router = model_router(settings)
        routed = router.resolve_messages_request(request)
        provider = provider_getter(routed.resolved.provider_id)
        provider.preflight_stream(
            routed.request,
            thinking_enabled=routed.resolved.thinking_enabled,
        )
        input_tokens = token_counter(
            routed.request.messages,
            routed.request.system,
            routed.request.tools,
        )
        usage["input_tokens"] = input_tokens
        request_id = f"crew_{agent_name}_{uuid.uuid4().hex[:12]}"

        stream = provider.stream_response(
            routed.request,
            input_tokens=input_tokens,
            request_id=request_id,
            thinking_enabled=routed.resolved.thinking_enabled,
        )
        async for event in iter_sse_events(stream):
            raw_events.append({"event": event.event, "data": event.data})
            _update_usage(event.data, usage)
            text_delta = _text_delta_from_event(event.data)
            if text_delta:
                text_parts.append(text_delta)
    except Exception as exc:
        return {
            "text": "",
            "usage": usage,
            "raw": {
                "agent_name": agent_name,
                "error_type": type(exc).__name__,
                "message": redact_secrets(str(exc)),
            },
        }

    return {
        "text": redact_secrets("".join(text_parts)),
        "usage": usage,
        "raw": {"events": raw_events},
    }


def _update_usage(data: dict[str, Any], usage: dict[str, int]) -> None:
    message = data.get("message")
    if isinstance(message, dict):
        message_usage = message.get("usage")
        if isinstance(message_usage, dict):
            _copy_usage(message_usage, usage)

    event_usage = data.get("usage")
    if isinstance(event_usage, dict):
        _copy_usage(event_usage, usage)


def _copy_usage(source: dict[str, Any], target: dict[str, int]) -> None:
    input_tokens = source.get("input_tokens")
    output_tokens = source.get("output_tokens")
    if isinstance(input_tokens, int):
        target["input_tokens"] = input_tokens
    if isinstance(output_tokens, int):
        target["output_tokens"] = output_tokens


def _text_delta_from_event(data: dict[str, Any]) -> str:
    block = data.get("content_block")
    if isinstance(block, dict) and block.get("type") == "text":
        text = block.get("text")
        return text if isinstance(text, str) else ""

    delta = data.get("delta")
    if not isinstance(delta, dict):
        return ""
    if delta.get("type") != "text_delta":
        return ""
    text = delta.get("text")
    return text if isinstance(text, str) else ""
