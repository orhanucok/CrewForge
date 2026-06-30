"""Finalizer agent node for Crew Mode."""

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
from core.crew.safety import redact_secrets
from core.crew.state import (
    CrewState,
    add_error,
    add_status_event,
    ensure_state_defaults,
)

_TEST_COMMANDS = (
    "uv run ruff format",
    "uv run ruff check",
    "uv run ty check",
    "uv run pytest",
)


async def run(
    state: CrewState,
    *,
    settings: Any,
    provider_getter: llm_adapter.ProviderGetter,
    token_counter: llm_adapter.TokenCounter,
) -> CrewState:
    """Run the Finalizer agent."""

    ensure_state_defaults(state)
    add_status_event(state, "Finalizer started.")
    user_text = (
        "Plan:\n"
        f"{json_block(state.get('plan', {}))}\n\n"
        "Research notes:\n"
        f"{json_block(state.get('research_notes', {}))}\n\n"
        "Coder output:\n"
        f"{redact_secrets(state.get('coder_output', ''))}\n\n"
        "Patch files:\n"
        f"{json_block(state.get('patch_files', []))}\n\n"
        "Reviewer notes:\n"
        f"{json_block(state.get('reviewer_notes', {}))}\n\n"
        "Errors:\n"
        f"{json_block(state.get('errors', []))}"
    )
    result = await llm_adapter.call_crew_llm(
        resolve_role_model(settings, "finalizer"),
        crew_messages(load_prompt("finalizer"), user_text),
        "finalizer",
        settings=settings,
        provider_getter=provider_getter,
        token_counter=token_counter,
    )
    apply_usage(state, "finalizer", result)
    text = text_result(result)
    if not text:
        error = raw_error(result) or "Finalizer returned no text."
        add_error(state, error)
        text = _fallback_final_answer(state)
    state["final_answer"] = _complete_final_answer(redact_secrets(text), state)
    add_status_event(state, "Finalizer completed the response.")
    return state


def _complete_final_answer(answer: str, state: CrewState) -> str:
    parts = [answer.strip() or _fallback_final_answer(state)]
    patch = state.get("patch")
    if isinstance(patch, str) and patch and patch not in answer:
        parts.append(f"Patch:\n```diff\n{patch}\n```")
    if "uv run pytest" not in answer:
        commands = "\n".join(f"- {command}" for command in _TEST_COMMANDS)
        parts.append(f"Tests to run:\n{commands}")
    if state.get("errors") and "Known limitations" not in answer:
        parts.append("Known limitations:\n- " + "\n- ".join(state["errors"]))
    return redact_secrets("\n\n".join(parts))


def _fallback_final_answer(state: CrewState) -> str:
    changed_files = state.get("patch_files", [])
    files = ", ".join(changed_files) if changed_files else "None"
    return (
        "Summary:\n"
        "Crew Mode completed with degraded finalization.\n\n"
        f"Changed files:\n{files}\n\n"
        "Known limitations:\n"
        "- Finalizer model output was unavailable."
    )
