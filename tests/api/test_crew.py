from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from unittest.mock import MagicMock

import pytest

from api.model_catalog import build_models_list_response
from api.models.anthropic import Message, MessagesRequest
from api.request_pipeline import ApiRequestPipeline
from config.settings import Settings
from core.anthropic.stream_contracts import parse_sse_text
from core.crew import graph
from core.crew.llm_adapter import call_crew_llm
from core.crew.router import is_crew_model, resolve_role_model, validate_file_path
from core.crew.safety import redact_secrets, safe_parse_json
from core.crew.state import CrewState
from providers.base import BaseProvider, ProviderConfig
from providers.exceptions import InvalidRequestError


def test_crew_pseudo_model_detection() -> None:
    assert is_crew_model("crew/auto") is True
    assert is_crew_model("crew/feature") is True
    assert is_crew_model("crew/bugfix") is True
    assert is_crew_model("crew/review") is True


def test_invalid_crew_model_rejected() -> None:
    provider_getter = MagicMock()
    pipeline = ApiRequestPipeline(_settings(), provider_getter=provider_getter)
    request = MessagesRequest(
        model="crew/random",
        messages=[Message(role="user", content="hi")],
        max_tokens=32,
    )

    with pytest.raises(InvalidRequestError):
        pipeline.create_message(request)

    assert is_crew_model("crew/random") is False
    provider_getter.assert_not_called()


def test_validate_file_path() -> None:
    assert validate_file_path("core/crew/router.py") is True
    assert validate_file_path("/etc/passwd") is False
    assert validate_file_path("../secret.txt") is False
    assert validate_file_path("~/secret.txt") is False
    assert validate_file_path("core/../secret.txt") is False


def test_safe_parse_json_fallback_reviewer_blocks() -> None:
    state: CrewState = {}

    parsed = safe_parse_json("not json", "reviewer", state)

    assert parsed["approved"] is False
    blocking_issues = parsed["blocking_issues"]
    assert isinstance(blocking_issues, list)
    assert "Reviewer JSON parse failed." in blocking_issues
    assert state["errors"]


@pytest.mark.asyncio
async def test_langgraph_workflow_happy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, dict[str, object]]] = []

    async def fake_call_crew_llm(
        model_slug: str,
        messages: list[dict[str, object]],
        agent_name: str,
        **kwargs: object,
    ) -> dict[str, object]:
        calls.append((agent_name, model_slug, kwargs))
        return _agent_response(agent_name)

    monkeypatch.setattr(graph, "_load_langgraph", lambda: (FakeStateGraph, "__end__"))
    monkeypatch.setattr("core.crew.llm_adapter.call_crew_llm", fake_call_crew_llm)

    chunks = [
        chunk
        async for chunk in graph.stream_crew_anthropic_response(
            MessagesRequest(
                model="crew/auto",
                messages=[Message(role="user", content="Build Crew Mode")],
                max_tokens=64,
            ),
            selected_crew_mode="crew/auto",
            settings=_settings(
                model_crew_planner="open_router/planner",
                model_crew_coder="gemini/coder",
                model_crew_finalizer="groq/finalizer",
            ),
            provider_getter=MagicMock(),
            token_counter=lambda *_args: 11,
        )
    ]

    assert [call[0] for call in calls] == [
        "planner",
        "researcher",
        "coder",
        "reviewer",
        "finalizer",
    ]
    assert [call[1] for call in calls] == [
        "open_router/planner",
        "nvidia_nim/default",
        "gemini/coder",
        "nvidia_nim/default",
        "groq/finalizer",
    ]
    assert all("provider_getter" in call[2] for call in calls)
    events = parse_sse_text("".join(chunks))
    assert events[0].event == "message_start"
    assert events[-1].event == "message_stop"
    assert any(
        event.event == "content_block_delta"
        and event.data["delta"]["text"].startswith("Summary:")
        for event in events
    )


def test_normal_model_not_crew() -> None:
    assert is_crew_model("open_router/openrouter/free") is False


def test_crew_disabled() -> None:
    settings = _settings(crew_enabled=False)
    models = build_models_list_response(settings, None)
    ids = [model.id for model in models.data]
    assert "crew/auto" not in ids

    pipeline = ApiRequestPipeline(settings, provider_getter=MagicMock())
    request = MessagesRequest(
        model="crew/auto",
        messages=[Message(role="user", content="hi")],
        max_tokens=32,
    )
    with pytest.raises(InvalidRequestError, match="disabled"):
        pipeline.create_message(request)


def test_missing_role_model_fallback() -> None:
    settings = _settings(model_crew_planner=None)

    assert resolve_role_model(settings, "planner") == "nvidia_nim/default"


def test_secret_redaction() -> None:
    text = "sk-test-secret OPENROUTER_API_KEY=abc123 GEMINI_API_KEY=abc123"

    redacted = redact_secrets(text)

    assert "sk-test-secret" not in redacted
    assert "OPENROUTER_API_KEY=abc123" not in redacted
    assert "GEMINI_API_KEY=abc123" not in redacted
    assert "OPENROUTER_API_KEY=<redacted>" in redacted
    assert "GEMINI_API_KEY=<redacted>" in redacted


def test_secret_redaction_provider_token_formats() -> None:
    text = (
        "nvapi-abc123def456 gsk_abc123def456 fw_abc123def456 "
        "AIzaSyA1234567890abcdef "
        "Bearer abc123def456 "
        'MISTRAL_SECRET="topsecret" DEEPSEEK_TOKEN: tok_value PASSWORD=hunter2'
    )

    redacted = redact_secrets(text)

    for leaked in (
        "nvapi-abc123def456",
        "gsk_abc123def456",
        "fw_abc123def456",
        "AIzaSyA1234567890abcdef",
        "topsecret",
        "tok_value",
        "hunter2",
    ):
        assert leaked not in redacted

    assert "Bearer <redacted>" in redacted
    assert "MISTRAL_SECRET=<redacted>" in redacted


@pytest.mark.asyncio
async def test_reviewer_retry_path(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    reviewer_calls = 0

    async def fake_call_crew_llm(
        model_slug: str,
        messages: list[dict[str, object]],
        agent_name: str,
        **kwargs: object,
    ) -> dict[str, object]:
        nonlocal reviewer_calls
        calls.append(agent_name)
        if agent_name == "reviewer":
            reviewer_calls += 1
            if reviewer_calls == 1:
                return _normalized(
                    '{"blocking_issues":["Needs fix"],'
                    '"non_blocking_suggestions":[],"approved":false,'
                    '"required_tests":["pytest"]}'
                )
        return _agent_response(agent_name)

    monkeypatch.setattr(graph, "_load_langgraph", lambda: (FakeStateGraph, "__end__"))
    monkeypatch.setattr("core.crew.llm_adapter.call_crew_llm", fake_call_crew_llm)

    state = await graph.run_crew_workflow(
        MessagesRequest(
            model="crew/auto",
            messages=[Message(role="user", content="Fix bug")],
            max_tokens=64,
        ),
        selected_crew_mode="crew/auto",
        settings=_settings(),
        provider_getter=MagicMock(),
        token_counter=lambda *_args: 5,
    )

    assert calls.count("coder") == 2
    assert state["iteration_count"] == 1
    assert state["reviewer_notes"]["approved"] is True


@pytest.mark.asyncio
async def test_reviewer_blocking_issue_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_call_crew_llm(
        model_slug: str,
        messages: list[dict[str, object]],
        agent_name: str,
        **kwargs: object,
    ) -> dict[str, object]:
        if agent_name == "coder":
            return _normalized(
                "--- a/../secret.txt\n"
                "+++ b/../secret.txt\n"
                "@@ -1 +1 @@\n"
                "-old\n"
                "+OPENROUTER_API_KEY=abc123\n"
            )
        if agent_name == "reviewer":
            return _normalized(
                '{"blocking_issues":[],"non_blocking_suggestions":[],'
                '"approved":true,"required_tests":[]}'
            )
        return _agent_response(agent_name)

    monkeypatch.setattr(graph, "_load_langgraph", lambda: (FakeStateGraph, "__end__"))
    monkeypatch.setattr("core.crew.llm_adapter.call_crew_llm", fake_call_crew_llm)

    state = await graph.run_crew_workflow(
        MessagesRequest(
            model="crew/bugfix",
            messages=[Message(role="user", content="Fix unsafe patch")],
            max_tokens=64,
        ),
        selected_crew_mode="crew/bugfix",
        settings=_settings(),
        provider_getter=MagicMock(),
        token_counter=lambda *_args: 5,
    )

    assert state["reviewer_notes"]["approved"] is False
    assert state["iteration_count"] == 2
    assert "OPENROUTER_API_KEY=abc123" not in state["final_answer"]


@pytest.mark.asyncio
async def test_llm_adapter_normalizes_text() -> None:
    provider = FakeProvider()

    result = await call_crew_llm(
        "nvidia_nim/test-model",
        [{"role": "user", "content": "hi"}],
        "planner",
        settings=_settings(),
        provider_getter=lambda provider_id: _record_provider(provider, provider_id),
        token_counter=lambda *_args: 9,
    )

    assert result["text"] == "Hello from provider"
    assert result["usage"] == {"input_tokens": 9, "output_tokens": 4}
    assert provider.provider_ids == ["nvidia_nim"]
    assert provider.requests[0].model == "test-model"


def test_safe_parse_json_fallback_planner() -> None:
    state: CrewState = {}

    parsed = safe_parse_json("```json\nnot json\n```", "planner", state)

    assert parsed["task_type"] == "unknown"
    risks = parsed["risks"]
    assert isinstance(risks, list)
    assert "Planner JSON parse failed." in risks
    assert state["errors"]


@pytest.mark.asyncio
async def test_langgraph_missing_clean_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph, "_load_langgraph", lambda: None)

    state = await graph.run_crew_workflow(
        MessagesRequest(
            model="crew/auto",
            messages=[Message(role="user", content="hi")],
            max_tokens=64,
        ),
        selected_crew_mode="crew/auto",
        settings=_settings(),
        provider_getter=MagicMock(),
        token_counter=lambda *_args: 1,
    )

    assert "LangGraph is unavailable" in state["errors"][0]
    assert "Traceback" not in state["final_answer"]


class FakeStateGraph:
    def __init__(self, _state_type: object) -> None:
        self.nodes: dict[str, Callable[[CrewState], Awaitable[CrewState]]] = {}
        self.edges: dict[str, str] = {}
        self.conditional_edges: dict[
            str,
            tuple[Callable[[CrewState], str], dict[str, str]],
        ] = {}
        self.entry = ""

    def add_node(
        self,
        name: str,
        node: Callable[[CrewState], Awaitable[CrewState]],
    ) -> None:
        self.nodes[name] = node

    def set_entry_point(self, name: str) -> None:
        self.entry = name

    def add_edge(self, start: str, end: str) -> None:
        self.edges[start] = end

    def add_conditional_edges(
        self,
        start: str,
        route: Callable[[CrewState], str],
        mapping: dict[str, str],
    ) -> None:
        self.conditional_edges[start] = (route, mapping)

    def compile(self) -> FakeCompiledGraph:
        return FakeCompiledGraph(self)


class FakeCompiledGraph:
    def __init__(self, builder: FakeStateGraph) -> None:
        self.builder = builder

    async def ainvoke(self, state: CrewState) -> CrewState:
        current = self.builder.entry
        while current != "__end__":
            state = await self.builder.nodes[current](state)
            if current in self.builder.conditional_edges:
                route, mapping = self.builder.conditional_edges[current]
                current = mapping[route(state)]
            else:
                current = self.builder.edges[current]
        return state


class FakeProvider(BaseProvider):
    def __init__(self) -> None:
        super().__init__(ProviderConfig(api_key="test"))
        self.provider_ids: list[str] = []
        self.requests: list[Any] = []

    def preflight_stream(
        self,
        request: Any,
        *,
        thinking_enabled: bool | None = None,
    ) -> None:
        self.requests.append(request)

    async def cleanup(self) -> None:
        return None

    async def list_model_ids(self) -> frozenset[str]:
        return frozenset({"test-model"})

    async def stream_response(
        self,
        request: Any,
        input_tokens: int = 0,
        *,
        request_id: str | None = None,
        thinking_enabled: bool | None = None,
    ) -> AsyncIterator[str]:
        yield (
            "event: message_start\n"
            'data: {"type":"message_start","message":{"usage":'
            '{"input_tokens":9,"output_tokens":1}}}\n\n'
        )
        yield (
            "event: content_block_delta\n"
            'data: {"type":"content_block_delta","index":0,'
            '"delta":{"type":"text_delta","text":"Hello from provider"}}\n\n'
        )
        yield (
            "event: message_delta\n"
            'data: {"type":"message_delta","usage":'
            '{"input_tokens":9,"output_tokens":4}}\n\n'
        )
        yield 'event: message_stop\ndata: {"type":"message_stop"}\n\n'


def _record_provider(provider: FakeProvider, provider_id: str) -> FakeProvider:
    provider.provider_ids.append(provider_id)
    return provider


def _settings(
    *,
    crew_enabled: bool = True,
    model_crew_planner: str | None = None,
    model_crew_coder: str | None = None,
    model_crew_finalizer: str | None = None,
) -> Settings:
    return Settings.model_construct(
        model="nvidia_nim/default",
        model_opus=None,
        model_sonnet=None,
        model_haiku=None,
        crew_enabled=crew_enabled,
        model_crew_planner=model_crew_planner,
        model_crew_researcher=None,
        model_crew_coder=model_crew_coder,
        model_crew_reviewer=None,
        model_crew_finalizer=model_crew_finalizer,
        enable_model_thinking=True,
    )


def _agent_response(agent_name: str) -> dict[str, object]:
    responses = {
        "planner": (
            '{"task_type":"feature","summary":"Add Crew Mode",'
            '"plan_steps":["Plan"],"files_to_inspect":["api/request_pipeline.py"],'
            '"risks":[]}'
        ),
        "researcher": (
            '{"relevant_files":["api/request_pipeline.py"],'
            '"integration_points":["pipeline"],"constraints":[],"notes":[]}'
        ),
        "coder": (
            "--- a/core/crew/router.py\n"
            "+++ b/core/crew/router.py\n"
            "@@ -1 +1 @@\n"
            "-old\n"
            "+new\n"
        ),
        "reviewer": (
            '{"blocking_issues":[],"non_blocking_suggestions":[],'
            '"approved":true,"required_tests":["uv run pytest"]}'
        ),
        "finalizer": "Summary:\nCrew final response.\n\nKnown limitations:\nNone.",
    }
    return _normalized(responses[agent_name])


def _normalized(text: str) -> dict[str, object]:
    return {
        "text": text,
        "usage": {"input_tokens": 1, "output_tokens": 1},
        "raw": {},
    }
