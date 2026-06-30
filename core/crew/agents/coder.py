"""Lead Coder agent node for Crew Mode."""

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
from core.crew.safety import extract_patch_files, extract_unified_diff, redact_secrets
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
    """Run the Lead Coder agent."""

    ensure_state_defaults(state)
    add_status_event(state, "Lead Coder started.")
    system_text = "\n\n".join(
        [
            load_prompt("coder"),
            load_skills("backend", "provider-adapter", "testing", "security"),
        ]
    )
    user_text = (
        "Plan:\n"
        f"{json_block(state.get('plan', {}))}\n\n"
        "Research notes:\n"
        f"{json_block(state.get('research_notes', {}))}\n\n"
        "Reviewer notes from previous attempt, if any:\n"
        f"{json_block(state.get('reviewer_notes', {}))}\n\n"
        f"Iteration count: {state.get('iteration_count', 0)}"
    )
    result = await llm_adapter.call_crew_llm(
        resolve_role_model(settings, "coder"),
        crew_messages(system_text, user_text),
        "coder",
        settings=settings,
        provider_getter=provider_getter,
        token_counter=token_counter,
    )
    apply_usage(state, "coder", result)
    text = text_result(result)
    if not text:
        error = raw_error(result) or "Lead Coder returned no text."
        add_error(state, error)
    state["coder_output"] = redact_secrets(text)

    patch = extract_unified_diff(text)
    if patch is None:
        state["patch"] = None
        state["patch_files"] = []
        add_status_event(state, "Lead Coder completed without a valid unified diff.")
        return state

    patch = redact_secrets(patch)
    patch_files, invalid_files = extract_patch_files(patch)
    if invalid_files:
        add_error(
            state,
            "Lead Coder patch referenced invalid paths: "
            + ", ".join(sorted(invalid_files)),
        )
        state["patch"] = None
        state["patch_files"] = []
        return state

    state["patch"] = patch
    state["patch_files"] = patch_files
    add_status_event(state, "Lead Coder prepared a unified diff.")
    return state
