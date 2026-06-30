# CrewForge Implementation Notes

## Integration Points Found

Phase 1 root listing found these repository entries: `.github/`, `api/`, `assets/`, `cli/`, `config/`, `core/`, `messaging/`, `providers/`, `scripts/`, `smoke/`, `tests/`, `.env.example`, `.gitignore`, `.python-version`, `AGENTS.md`, `ARCHITECTURE.md`, `CLAUDE.md`, `LICENSE`, `pyproject.toml`, `README.md`, `server.py`, and `uv.lock`.

`AGENTS.md` requires `uv run` workflows, Ruff formatting/checking, `uv run ty check`, `uv run pytest`, no `# type: ignore` or `# ty: ignore`, simple modular changes, tests for new behavior, and a semver bump plus `uv lock` for production changes on main. This change is a new runtime capability, so the version bump should be minor.

`server.py` is the app entry point. It creates `app = create_asgi_app()` from `api.app` and only runs uvicorn when executed as `__main__`. The FastAPI routes are not defined directly in `server.py`; they are registered by `api.app.create_app()`.

`/v1/messages` is handled by `api.routes.create_message()`, which delegates to `ApiRequestPipeline.create_message()` in `api/request_pipeline.py`. The pipeline validates non-empty messages, resolves model routing through `api/model_router.py`, applies message-only routing policies and intercepts, rejects unsupported server tools, then calls the provider stream path.

`/v1/responses` is handled by `api.routes.create_response()`, which delegates to `ApiRequestPipeline.create_response()`. It rejects `stream=false`, converts the OpenAI Responses request to Anthropic Messages with `core.openai_responses.OpenAIResponsesAdapter.to_anthropic_payload()`, resolves the model through the same `ModelRouter`, calls the same provider stream path, then converts Anthropic SSE back to Responses SSE with `OpenAIResponsesAdapter.iter_sse_from_anthropic()`.

Model routing lives in `api/model_router.py`. `ModelRouter.resolve()` supports direct provider-prefixed model refs, gateway model ids decoded by `api/gateway_model_ids.py`, and fallback Claude model tier routing through `Settings.resolve_model()`. Normal provider ids come from `config.provider_catalog.SUPPORTED_PROVIDER_IDS`.

The model list lives in `api/model_catalog.py`. `build_models_list_response()` advertises configured provider refs, cached provider-discovered refs from `ProviderRegistry`, and built-in Claude compatibility models. Crew pseudo-models should be appended here when enabled.

Config/env loading lives in `config/settings.py`. Settings are Pydantic settings loaded from `.env`, the managed env file from `config.paths.managed_env_path()`, and optional `FCC_ENV_FILE`, with process env also considered. Admin config metadata and managed env persistence live in `api/admin_config.py`.

The existing model-calling mechanism is the provider stream path: `ApiRequestPipeline._provider_stream()` resolves a `BaseProvider` with the injected `provider_getter`, calls `provider.preflight_stream()`, counts input tokens, then returns `provider.stream_response(request, input_tokens=..., request_id=..., thinking_enabled=...)` wrapped in `core.trace.traced_async_stream()`. Providers implement `BaseProvider.stream_response()` as an async iterator of Anthropic SSE strings. The mechanism is async, streaming, Anthropic-Messages-shaped internally, and depends on a provider getter supplied by the FastAPI request pipeline. It does not require auth headers inside the provider call because credentials are loaded through `Settings` and `ProviderRegistry`.

`core/crew/llm_adapter.py` is needed because LangGraph nodes need a thin, non-direct-client wrapper around the existing provider stream path. The adapter should use `ModelRouter`, the existing provider getter, `MessagesRequest`, token counting, and SSE parsing/normalization rather than creating any direct OpenAI, Anthropic, or LangChain ChatModel client.

Provider construction and provider model cache live in `providers/registry.py`. Provider credentials, default base URLs, transport type, and capabilities are described in `config/provider_catalog.py`. `providers/base.py` defines `BaseProvider`, `ProviderConfig`, `preflight_stream()`, `list_model_ids()`, and `stream_response()`.

Admin UI stack found: server-rendered static `api/admin_static/index.html`, `api/admin_static/admin.css`, and vanilla JavaScript in `api/admin_static/admin.js`. The UI is data-driven by `api/admin_config.py` sections and fields. No React, Vue, Svelte, or frontend build system is present.

Existing streaming/status behavior found: Anthropic SSE building lives in `core/anthropic/sse.py`; provider-side stream error SSE lives in `core/anthropic/provider_stream_error.py`; OpenAI Responses SSE conversion lives in `core/openai_responses/`; stream lifecycle trace/status logging lives in `core/trace.py` via `trace_event()` and `traced_async_stream()`. NOT FOUND: any existing Crew-specific status event system.

Existing tests are under `tests/`, with API tests under `tests/api/`, provider tests under `tests/providers/`, core protocol tests under `tests/core/`, and contract tests under `tests/contracts/`. New Crew tests should use the existing `tests/` tree, preferably `tests/api/test_crew.py` for routing/API behavior and direct core imports for unit behavior.

Dependency management file found: `pyproject.toml` uses `[project].dependencies` for runtime dependencies, `[dependency-groups].dev` for dev tools, and `uv.lock` is present. Runtime dependencies are an unsorted list. LangGraph belongs in `[project].dependencies` because Crew Mode runs at runtime.

## Expected Response Format

Anthropic-style `/v1/messages` is handled by `api.routes.create_message()` and `ApiRequestPipeline.create_message()`. Normal provider execution returns `StreamingResponse` with `text/event-stream` and headers from `core.anthropic.sse.ANTHROPIC_SSE_RESPONSE_HEADERS`.

The Anthropic SSE stream uses events such as `message_start`, `content_block_start`, `content_block_delta`, `content_block_stop`, `message_delta`, and `message_stop`. `SSEBuilder.message_start()` includes a message object with `id`, `type="message"`, `role="assistant"`, `content`, `model`, `stop_reason`, `stop_sequence`, and `usage`. Text content is streamed as `content_block_delta` with `delta.type="text_delta"` and `delta.text`. Final usage is represented on `message_delta` as `input_tokens` and `output_tokens`. A non-stream local optimization may return `MessagesResponse`, whose fields are `id`, `model`, `role`, `content`, `type`, `stop_reason`, `stop_sequence`, and `usage`.

Codex/OpenAI-style `/v1/responses` is handled by `api.routes.create_response()` and `ApiRequestPipeline.create_response()`. It supports streaming only: omitted `stream` or `stream=true` is accepted, while `stream=false` returns a 400 OpenAI-style error envelope.

The `/v1/responses` stream returns OpenAI Responses SSE events from `core/openai_responses/stream_state.py`, including `response.created`, output item/content events, text delta/done events, and terminal `response.completed` or `response.failed`. The completed response object includes `id`, `object="response"`, `created_at`, `status`, `model`, `output`, `parallel_tool_calls`, `tool_choice`, `temperature`, `top_p`, `max_output_tokens`, `usage`, and `error`.

Errors for `/v1/messages` use the app `ProviderError` handler in `api/app.py`, returning JSON with `type="error"` and `error={type,message}`. Unexpected pipeline errors become HTTP 500 with a sanitized user-facing message. Provider streaming failures may also be represented as Anthropic SSE error/text events by provider transports. Errors for `/v1/responses` are returned with `OpenAIResponsesAdapter.error_payload()`, shaped as `{"error": {"message": ..., "type": ..., "param": null, "code": null}}`.

Crew Mode final output must therefore be emitted as Anthropic SSE on `/v1/messages`, letting `/v1/responses` reuse the existing Responses adapter. Internal `_crew_status` metadata, if added, must not change these public response envelopes.

## Repo-Specific Conventions

Use `uv` and existing commands only; do not run `uv add`, do not create `requirements.txt`, and do not install system packages. Safe checks are `uv run ruff format`, `uv run ruff check`, `uv run ty check`, and `uv run pytest`.

All new Python modules need module-level docstrings and practical type hints. Do not add `# type: ignore` or `# ty: ignore`.

Keep shared protocol logic under `core/`, route/pipeline behavior under `api/`, settings under `config/`, and provider-specific logic under `providers/`. Preserve `server.py` as the entry point and keep route handlers thin.

Normal provider routing must stay on the original `ModelRouter` and provider stream path. Crew routing should be detected before normal provider resolution only for valid or invalid `crew/...` pseudo-models.

Admin UI changes should use the existing manifest-driven vanilla HTML/CSS/JS stack. Crew settings should be added to `Settings`, `.env.example`, and `api/admin_config.py` so the UI reads and writes the same env-backed fields the backend uses.

The existing trace helpers redact credential-shaped keys but request text can be logged when raw/trace logging is enabled. Crew code must apply stricter redaction before prompts, errors, status events, logs, frontend-visible state, and final output.

LangGraph should be imported lazily behind an availability guard so normal provider slugs continue to work when LangGraph is missing or not installed. Invalid `crew/...` slugs must return a clean invalid-model error and must not invoke LangGraph.

New production code changes should bump `[project].version` in `pyproject.toml` from `2.3.14` to the next minor version and should update `uv.lock` if feasible. If lock refresh cannot be run because dependency resolution needs unavailable network access, document that in this file.

## Files Changed

- `api/request_pipeline.py`: intercepts valid and invalid `crew/...` model slugs before normal provider routing for `/v1/messages` and `/v1/responses`.
- `api/model_catalog.py`: exposes `crew/auto`, `crew/feature`, `crew/bugfix`, and `crew/review` when Crew Mode is enabled.
- `api/admin_config.py`, `api/admin_routes.py`, `api/admin_static/admin.js`, `api/admin_static/admin.css`: add Crew settings and role test controls using the existing vanilla Admin UI stack.
- `cli/doctor.py`: adds local `crewforge-doctor` / `fcc-doctor` diagnostics for config, commands, provider credentials, Crew resources, LangGraph, and Admin UI URL.
- `config/settings.py`: adds `CREW_ENABLED` and role model override settings.
- `core/crew/`: adds Crew state, router helpers, safety helpers, lazy LangGraph workflow, existing-provider LLM adapter, agent nodes, prompts, and local skills.
- `core/anthropic/tokens.py`, `core/openai_responses/usage.py`: make token estimators tolerate missing local `tiktoken` cache/network by using fallback estimates.
- `.env.example`: adds the required Crew Mode env section.
- `.gitignore`: ignores sandbox-generated uv/test-home folders plus build artifacts.
- `GITHUB_RELEASE_CHECKLIST.md`: adds pre-publish checks for the CrewForge fork.
- `INSTALL_CREWFORGE.bat`, `START_CREWFORGE.bat`, `CHECK_CREWFORGE.bat`, `scripts/install.ps1`: add a Windows one-click local checkout installer, launcher, and diagnostics entrypoint.
- `scripts/ci.ps1`, `scripts/ci.sh`: keep suppression checks out of generated/cache/build folders.
- `README.md`: documents Crew Mode usage, role model configuration, local one-click install, and the release checklist.
- `pyproject.toml`, `uv.lock`: bump package version to `2.4.0`, add `langgraph>=0.2.0`, register doctor commands, and force-include Crew prompt/skill resources in the wheel.
- `tests/api/test_crew.py`: adds mock-based Crew routing, safety, workflow, retry, and adapter tests.
- `tests/api/test_request_utils.py`, `tests/core/openai_responses/test_usage.py`, `tests/contracts/test_architecture_contracts.py`, `tests/scripts/test_installers.py`, `tests/scripts/test_ci_scripts.py`, `tests/scripts/test_uninstallers.py`, `tests/cli/test_codex_model_catalog.py`: cover packaged Crew resources, offline token fallbacks, one-click local installer, and environment-tolerant script tests.

## Implementation Summary

Normal provider routing is preserved because `ApiRequestPipeline` only branches when `request.model` starts with `crew/`. Existing provider-prefixed slugs such as `open_router/...`, `nvidia_nim/...`, `gemini/...`, `groq/...`, `ollama/...`, `lmstudio/...`, and all other supported provider ids continue through `ModelRouter` and `_provider_stream()`.

Valid Crew slugs enter `core.crew.graph.stream_crew_anthropic_response()`. Invalid Crew slugs use `InvalidRequestError` with a clean model message and do not call the graph. `CREW_ENABLED=false` hides Crew models from `/v1/models` and rejects direct `crew/...` requests.

LangGraph is loaded with `importlib` inside `core/crew/graph.py`. If LangGraph is unavailable, only Crew requests return a clean final Crew error; normal provider slugs bypass Crew Mode before any LangGraph import is attempted.

The workflow has real callable nodes for Planner, Researcher, Lead Coder, Reviewer, and Finalizer. Each node updates `CrewState`, records status events, and calls LLMs through `core.crew.llm_adapter.call_crew_llm()`. Reviewer retry logic routes back to Lead Coder while `iteration_count < 2`.

The LLM adapter normalizes provider streams into:

```python
{
    "text": str,
    "usage": {"input_tokens": int, "output_tokens": int},
    "raw": dict,
}
```

The adapter uses the existing provider path via dynamically loaded `api.model_router.ModelRouter`, `api.models.anthropic.MessagesRequest`, the injected `provider_getter`, and `BaseProvider.stream_response()`. It does not create a direct OpenAI client, Anthropic client, or LangChain ChatModel client.

`safe_parse_json()` strips fenced/extra text, parses JSON, and falls back to agent-specific structures. Reviewer fallback sets `approved=false` and includes a blocking reviewer parse failure. Planner fallback sets `task_type="unknown"`.

`redact_secrets()` redacts `sk-test-secret`, `OPENROUTER_API_KEY=abc123`, `GEMINI_API_KEY=abc123`, generic `*_API_KEY=...`, and bearer-like tokens before prompts, errors, status events, and final output are assembled.

`validate_file_path()` only accepts relative paths that resolve inside the repository root, rejects absolute paths, `~`, drive/colon paths, and any `..` segment. Patch file metadata is derived only from validated unified diff paths.

Skills are loaded from `core/crew/skills/*/SKILL.md` by the agent prompt helpers. Tests mock `core.crew.llm_adapter.call_crew_llm`, proving each role passes the expected model slug into the adapter without live API keys.

## Admin UI

Admin UI stack found and preserved: static HTML, CSS, and vanilla JavaScript served by FastAPI. No frontend framework was added.

The Crew Mode section reads and writes the same backend env-backed settings:

- `CREW_ENABLED`
- `MODEL_CREW_PLANNER`
- `MODEL_CREW_RESEARCHER`
- `MODEL_CREW_CODER`
- `MODEL_CREW_REVIEWER`
- `MODEL_CREW_FINALIZER`

Each role has a Test button. The backend role test endpoint resolves blank role models through default `MODEL` and returns status labels including `working`, `missing key`, `failed`, `rate limited`, and `inherited from default MODEL`.

## How To Test Crew Mode

1. Set `CREW_ENABLED=true`.
2. Configure `MODEL` to a working provider-prefixed model.
3. Optionally set any `MODEL_CREW_*` override; leave blank to inherit `MODEL`.
4. Call `/v1/messages` or `/v1/responses` with `"model": "crew/auto"`.
5. Verify the response is a normal Anthropic Messages SSE stream or OpenAI Responses SSE stream, depending on endpoint.

Example models:

- `crew/auto`
- `crew/feature`
- `crew/bugfix`
- `crew/review`

## Checks Run

- `uv lock`: passed after directing uv cache and Python install paths to workspace-local temporary folders for this sandbox. Lock resolved LangGraph and transitive dependencies.
- `uv run ruff format`: passed; 15 files were reformatted on the first run, later runs reported no changes.
- `uv run ruff check`: passed.
- `uv run ty check`: passed.
- Targeted pytest: `uv run pytest tests/api/test_crew.py tests/api/test_model_listing.py tests/api/test_request_pipeline.py tests/contracts/test_import_boundaries.py -q` passed with `39 passed`.
- Additional targeted pytest: `tests/api/test_crew.py` passed with `14 passed`.
- Additional targeted pytest: `tests/api/test_model_listing.py tests/api/test_request_pipeline.py` passed with `12 passed`.
- Additional targeted pytest: `tests/api/test_app_lifespan_and_errors.py::test_create_app_writes_server_log_under_fcc_home` passed with `1 passed`.
- Windows one-click installer dry run passed with local `file:///.../free-claude-code-main` package installation, config initialization, and desktop shortcut creation.
- Targeted pytest after hardening: `tests/api/test_crew.py tests/api/test_model_listing.py tests/api/test_request_pipeline.py tests/contracts/test_import_boundaries.py tests/contracts/test_architecture_contracts.py tests/scripts/test_installers.py tests/core/openai_responses/test_usage.py -q` passed with `62 passed`.
- Script environment tests: `tests/scripts/test_uninstallers.py tests/cli/test_codex_model_catalog.py tests/scripts/test_ci_scripts.py -q` passed with `24 passed`, `9 skipped`.
- Full pytest after hardening passed with `1663 passed`, `10 skipped`, and `1 warning` in this sandbox when `HOME`, `USERPROFILE`, `TEMP`, and `TMP` were directed to workspace-local temporary folders.
- `uv build --wheel --out-dir .test-home/build-dist`: passed after temporary network permission for the build backend. Wheel built as `free_claude_code-2.4.0-py3-none-any.whl`.
- Wheel resource inspection passed; required Crew prompt and skill files were present in the wheel.

## Sandbox Cleanup Note

The sandbox rejected recursive deletion of generated `.venv`, `.uv-cache`, `.uv-python`, `.test-home`, `.pytest_cache`, and `.ruff_cache` directories inside the repo. They are ignored by `.gitignore`; delete them outside the sandbox before manual ZIP upload, or use git so ignored files are not committed.

## Known Limitations Of V1

- Crew Mode returns a final streamed assistant response and proposed unified diff; it does not apply patches to disk.
- Crew Mode does not execute arbitrary shell commands or inspect files beyond the context safely provided to the workflow.
- Streaming progress events are stored in `CrewState.status_events`; public response streaming remains compatible and does not expose a new independent streaming infrastructure.
- If LangGraph is missing, normal provider routing still works, but `crew/...` requests return a clean Crew unavailable response.
- Live provider integration tests are intentionally not included; unit tests mock LLM calls and do not require API keys.
