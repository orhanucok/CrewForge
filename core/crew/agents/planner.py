"""Planner agent node for Crew Mode."""

from __future__ import annotations

from typing import Any

from core.crew import llm_adapter
from core.crew.agents.shared import (
    apply_usage,
    crew_messages,
    json_block,
    load_prompt,
    raw_error,
    text_result,
)
from core.crew.router import resolve_role_model
from core.crew.safety import safe_parse_json
from core.crew.state import (
    CrewState,
    add_error,
    add_status_event,
    ensure_state_defaults,
)


async def run(
    state: CrewState,
    *,
    settings: Any,
    provider_getter: llm_adapter.ProviderGetter,
    token_counter: llm_adapter.TokenCounter,
) -> CrewState:
    """Run the Planner agent."""

    ensure_state_defaults(state)
    add_status_event(state, "Planner started.")
    prompt = load_prompt("planner")
    user_text = (
        "Original request:\n"
        f"{json_block(state.get('original_request', {}))}\n\n"
        "Normalized messages:\n"
        f"{json_block(state.get('normalized_messages', []))}"
    )
    result = await llm_adapter.call_crew_llm(
        resolve_role_model(settings, "planner"),
        crew_messages(prompt, user_text),
        "planner",
        settings=settings,
        provider_getter=provider_getter,
        token_counter=token_counter,
    )
    apply_usage(state, "planner", result)
    text = text_result(result)
    if not text:
        error = raw_error(result) or "Planner returned no text."
        add_error(state, error)
    state["plan"] = safe_parse_json(text, "planner", state)
    add_status_event(state, "Planner created a structured plan.")
    return state
