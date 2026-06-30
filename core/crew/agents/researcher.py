"""Researcher agent node for Crew Mode."""

from __future__ import annotations

from typing import Any

from core.crew import llm_adapter
from core.crew.agents.shared import (
    apply_usage,
    crew_messages,
    json_block,
    load_prompt,
    load_skills,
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
    """Run the Researcher agent."""

    ensure_state_defaults(state)
    add_status_event(state, "Researcher started.")
    system_text = "\n\n".join(
        [
            load_prompt("researcher"),
            load_skills("backend", "provider-adapter", "security"),
        ]
    )
    user_text = (
        "Plan:\n"
        f"{json_block(state.get('plan', {}))}\n\n"
        "Repository context:\n"
        f"{json_block(state.get('repo_context', {}))}"
    )
    result = await llm_adapter.call_crew_llm(
        resolve_role_model(settings, "researcher"),
        crew_messages(system_text, user_text),
        "researcher",
        settings=settings,
        provider_getter=provider_getter,
        token_counter=token_counter,
    )
    apply_usage(state, "researcher", result)
    text = text_result(result)
    if not text:
        error = raw_error(result) or "Researcher returned no text."
        add_error(state, error)
    state["research_notes"] = safe_parse_json(text, "researcher", state)
    add_status_event(state, "Researcher captured integration constraints.")
    return state
