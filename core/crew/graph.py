"""LangGraph-backed Crew Mode workflow."""

from __future__ import annotations

import importlib
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from core.anthropic.sse import SSEBuilder
from core.crew import llm_adapter
from core.crew.agents import coder, finalizer, planner, researcher, reviewer
from core.crew.safety import redact_secrets
from core.crew.state import (
    CrewState,
    add_error,
    add_status_event,
    ensure_state_defaults,
)


def langgraph_available() -> bool:
    """Return whether LangGraph can be imported."""

    return _load_langgraph() is not None


async def run_crew_workflow(
    request: Any,
    *,
    selected_crew_mode: str,
    settings: Any,
    provider_getter: llm_adapter.ProviderGetter,
    token_counter: llm_adapter.TokenCounter,
) -> CrewState:
    """Run Planner -> Researcher -> Lead Coder -> Reviewer -> Finalizer."""

    state = _initial_state(request, selected_crew_mode)
    loaded = _load_langgraph()
    if loaded is None:
        add_error(state, "LangGraph is unavailable; Crew Mode cannot run.")
        state["final_answer"] = _clean_error_answer(state)
        return state

    state_graph, end_node = loaded
    workflow = state_graph(CrewState)

    async def planner_node(node_state: CrewState) -> CrewState:
        return await planner.run(
            ensure_state_defaults(node_state),
            settings=settings,
            provider_getter=provider_getter,
            token_counter=token_counter,
        )

    async def researcher_node(node_state: CrewState) -> CrewState:
        return await researcher.run(
            ensure_state_defaults(node_state),
            settings=settings,
            provider_getter=provider_getter,
            token_counter=token_counter,
        )

    async def coder_node(node_state: CrewState) -> CrewState:
        return await coder.run(
            ensure_state_defaults(node_state),
            settings=settings,
            provider_getter=provider_getter,
            token_counter=token_counter,
        )

    async def reviewer_node(node_state: CrewState) -> CrewState:
        return await reviewer.run(
            ensure_state_defaults(node_state),
            settings=settings,
            provider_getter=provider_getter,
            token_counter=token_counter,
        )

    async def finalizer_node(node_state: CrewState) -> CrewState:
        return await finalizer.run(
            ensure_state_defaults(node_state),
            settings=settings,
            provider_getter=provider_getter,
            token_counter=token_counter,
        )

    workflow.add_node("planner", planner_node)
    workflow.add_node("researcher", researcher_node)
    workflow.add_node("coder", coder_node)
    workflow.add_node("reviewer", reviewer_node)
    workflow.add_node("finalizer", finalizer_node)
    workflow.set_entry_point("planner")
    workflow.add_edge("planner", "researcher")
    workflow.add_edge("researcher", "coder")
    workflow.add_edge("coder", "reviewer")
    workflow.add_conditional_edges(
        "reviewer",
        _review_route,
        {"coder": "coder", "finalizer": "finalizer"},
    )
    workflow.add_edge("finalizer", end_node)

    try:
        result = await workflow.compile().ainvoke(state)
    except Exception as exc:
        add_error(state, redact_secrets(f"Crew workflow failed: {type(exc).__name__}"))
        state["final_answer"] = _clean_error_answer(state)
        return state

    return ensure_state_defaults(result)


async def stream_crew_anthropic_response(
    request: Any,
    *,
    selected_crew_mode: str,
    settings: Any,
    provider_getter: llm_adapter.ProviderGetter,
    token_counter: llm_adapter.TokenCounter,
) -> AsyncIterator[str]:
    """Run Crew Mode and emit a normal Anthropic-compatible SSE response."""

    state = await run_crew_workflow(
        request,
        selected_crew_mode=selected_crew_mode,
        settings=settings,
        provider_getter=provider_getter,
        token_counter=token_counter,
    )
    input_tokens = token_counter(request.messages, request.system, request.tools)
    answer = state.get("final_answer") or _clean_error_answer(state)
    for event in _text_to_anthropic_sse(
        request.model,
        redact_secrets(answer),
        input_tokens=input_tokens,
    ):
        yield event


def _initial_state(request: Any, selected_crew_mode: str) -> CrewState:
    state: CrewState = {
        "original_request": _jsonable_request(request),
        "normalized_messages": _jsonable_messages(request),
        "selected_crew_mode": selected_crew_mode,
        "repo_context": _repo_context(),
        "patch": None,
        "patch_files": [],
        "errors": [],
        "status_events": [],
        "token_usage": {},
        "iteration_count": 0,
    }
    add_status_event(state, "Crew workflow initialized.")
    return state


def _load_langgraph() -> tuple[Any, Any] | None:
    try:
        module = importlib.import_module("langgraph.graph")
    except Exception:
        return None
    state_graph = getattr(module, "StateGraph", None)
    end_node = getattr(module, "END", None)
    if state_graph is None or end_node is None:
        return None
    return state_graph, end_node


def _review_route(state: CrewState) -> str:
    notes = state.get("reviewer_notes", {})
    approved = isinstance(notes, dict) and notes.get("approved") is True
    iteration_count = state.get("iteration_count", 0)
    if approved:
        return "finalizer"
    if isinstance(iteration_count, int) and iteration_count < 2:
        return "coder"
    return "finalizer"


def _text_to_anthropic_sse(
    model: str,
    text: str,
    *,
    input_tokens: int,
) -> list[str]:
    builder = SSEBuilder(f"msg_{uuid.uuid4().hex}", model, input_tokens)
    events = [builder.message_start()]
    events.append(builder.start_text_block())
    if text:
        events.append(builder.emit_text_delta(text))
    events.append(builder.stop_text_block())
    events.append(builder.message_delta("end_turn", builder.estimate_output_tokens()))
    events.append(builder.message_stop())
    return events


def _jsonable_request(request: Any) -> dict[str, object]:
    data = request.model_dump(mode="json", exclude_none=True)
    return {str(key): value for key, value in data.items()}


def _jsonable_messages(request: Any) -> list[dict[str, object]]:
    messages: list[dict[str, object]] = []
    for message in request.messages:
        dumped = message.model_dump(mode="json", exclude_none=True)
        messages.append({str(key): value for key, value in dumped.items()})
    return messages


def _repo_context() -> dict[str, object]:
    root = Path(__file__).resolve().parents[2]
    return {
        "repo_root": str(root),
        "phase_1_notes": "CREWFORGE_IMPLEMENTATION_NOTES.md",
        "known_integration_points": [
            "server.py",
            "api/routes.py",
            "api/request_pipeline.py",
            "api/model_router.py",
            "api/model_catalog.py",
            "config/settings.py",
            "providers/base.py",
            "providers/registry.py",
            "api/admin_config.py",
            "api/admin_static/admin.js",
            "tests/",
        ],
        "execution_limits": [
            "No arbitrary shell execution in Crew Mode v1.",
            "Only Lead Coder may produce a patch.",
            "Patch paths must be relative and inside the repository root.",
        ],
    }


def _clean_error_answer(state: CrewState) -> str:
    errors = state.get("errors", [])
    detail = "; ".join(errors) if errors else "Crew Mode failed before final output."
    return redact_secrets(
        "Summary:\n"
        "Crew Mode could not complete the workflow.\n\n"
        "Known limitations:\n"
        f"- {detail}"
    )
