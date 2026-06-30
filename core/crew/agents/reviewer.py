"""Reviewer agent node for Crew Mode."""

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
from core.crew.safety import (
    extract_patch_files,
    is_unified_diff,
    redact_secrets,
    safe_parse_json,
    validate_file_path,
)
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
    """Run the Reviewer agent."""

    ensure_state_defaults(state)
    add_status_event(state, "Reviewer started.")
    system_text = "\n\n".join(
        [load_prompt("reviewer"), load_skills("code-review", "security", "testing")]
    )
    patch = state.get("patch") or ""
    user_text = (
        "Plan:\n"
        f"{json_block(state.get('plan', {}))}\n\n"
        "Research notes:\n"
        f"{json_block(state.get('research_notes', {}))}\n\n"
        "<patch>\n"
        f"{redact_secrets(patch)}\n"
        "</patch>"
    )
    result = await llm_adapter.call_crew_llm(
        resolve_role_model(settings, "reviewer"),
        crew_messages(system_text, user_text),
        "reviewer",
        settings=settings,
        provider_getter=provider_getter,
        token_counter=token_counter,
    )
    apply_usage(state, "reviewer", result)
    text = text_result(result)
    if not text:
        error = raw_error(result) or "Reviewer returned no text."
        add_error(state, error)

    notes = safe_parse_json(text, "reviewer", state)
    blocking_issues = _string_list(notes.get("blocking_issues"))
    blocking_issues.extend(_local_blocking_issues(state, patch))
    notes["blocking_issues"] = blocking_issues
    if blocking_issues or not isinstance(notes.get("approved"), bool):
        notes["approved"] = False

    state["reviewer_notes"] = notes
    if notes.get("approved") is True:
        add_status_event(state, "Reviewer approved the patch.")
        return state

    iteration_count = state.get("iteration_count", 0)
    state["iteration_count"] = (
        iteration_count + 1 if isinstance(iteration_count, int) else 1
    )
    add_status_event(state, "Reviewer requested changes.")
    return state


def _local_blocking_issues(state: CrewState, patch: str) -> list[str]:
    issues: list[str] = []
    if not patch:
        issues.append("No unified diff was produced.")
        return issues
    if not is_unified_diff(patch):
        issues.append("Patch is not valid unified diff format.")

    _valid_files, invalid_files = extract_patch_files(patch)
    issues.extend(f"Patch references invalid path: {path}" for path in invalid_files)
    issues.extend(
        f"Patch metadata contains invalid path: {path}"
        for path in state.get("patch_files", [])
        if not validate_file_path(path)
    )
    if redact_secrets(patch) != patch:
        issues.append("Patch appears to contain a secret.")
    return issues


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]
