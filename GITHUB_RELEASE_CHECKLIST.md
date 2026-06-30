# GitHub Release Checklist

Use this before publishing the CrewForge fork.

## Required Before Upload

- Do not commit generated folders such as `.venv/`, `.uv-cache/`, `.uv-python/`, `.test-home/`, `.pytest_cache/`, `.ruff_cache/`, or `__pycache__/`.
- Keep `.env` and real API keys out of GitHub. Publish `.env.example` only.
- Update README badges and install URLs that still point to `Alishahryar1/free-claude-code` after you know the final GitHub owner/repo.
- Run `INSTALL_CREWFORGE.bat` on a clean Windows machine or VM before announcing one-click install support.
- Run `CHECK_CREWFORGE.bat` or `crewforge-doctor` and resolve failed checks.
- Confirm the Admin UI opens at `http://127.0.0.1:8082/admin`.
- Confirm `/v1/models` shows `crew/auto`, `crew/feature`, `crew/bugfix`, and `crew/review` when `CREW_ENABLED=true`.
- Confirm `CREW_ENABLED=false` hides and rejects all `crew/...` model slugs.

## Safe Check Commands

```powershell
uv run ruff format
uv run ruff check
uv run ty check
uv run pytest
```

## Recommended Release Notes

- Crew Mode routes `crew/...` pseudo-models through LangGraph.
- Crew agents use the existing provider router; no direct OpenAI, Anthropic, or LangChain ChatModel clients are created by Crew Mode.
- Windows one-click local installer is available through `INSTALL_CREWFORGE.bat`.
- `START_CREWFORGE.bat` starts the installed launcher, with a local `uv run` fallback.
