"""Typed state for Crew Mode workflows."""

from __future__ import annotations

from typing import TypedDict


class CrewState(TypedDict, total=False):
    """Mutable state passed through the Crew Mode graph."""

    original_request: dict[str, object]
    normalized_messages: list[dict[str, object]]
    selected_crew_mode: str
    repo_context: dict[str, object]
    plan: dict[str, object]
    research_notes: dict[str, object]
    coder_output: str
    patch: str | None
    patch_files: list[str]
    reviewer_notes: dict[str, object]
    final_answer: str
    errors: list[str]
    status_events: list[str]
    token_usage: dict[str, int]
    iteration_count: int


def ensure_state_defaults(state: CrewState) -> CrewState:
    """Initialize optional Crew state fields with safe defaults."""

    if "errors" not in state:
        state["errors"] = []
    if "status_events" not in state:
        state["status_events"] = []
    if "token_usage" not in state:
        state["token_usage"] = {}
    if "patch_files" not in state:
        state["patch_files"] = []
    if not isinstance(state.get("patch"), str):
        state["patch"] = None
    iteration_count = state.get("iteration_count")
    state["iteration_count"] = (
        iteration_count if isinstance(iteration_count, int) else 0
    )
    return state


def add_status_event(state: CrewState, event: str) -> None:
    """Append a sanitized workflow status event."""

    ensure_state_defaults(state)
    state["status_events"].append(event)


def add_error(state: CrewState, error: str) -> None:
    """Append a workflow error without raising."""

    ensure_state_defaults(state)
    state["errors"].append(error)


def set_agent_token_usage(
    state: CrewState,
    agent_name: str,
    input_tokens: int,
    output_tokens: int,
) -> None:
    """Record total token usage for one Crew agent."""

    ensure_state_defaults(state)
    if input_tokens < 0 or output_tokens < 0:
        state["token_usage"][agent_name] = -1
        return
    state["token_usage"][agent_name] = input_tokens + output_tokens
