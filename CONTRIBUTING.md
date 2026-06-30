# Contributing to CrewForge

Thanks for your interest in improving CrewForge! This project is a fork of
[free-claude-code](https://github.com/Alishahryar1/free-claude-code) extended
with a LangGraph-powered Crew Mode. Contributions of all sizes are welcome.

## Development setup

CrewForge uses [uv](https://github.com/astral-sh/uv) for dependency management
and Python 3.11+.

```bash
# Install dependencies (creates .venv automatically)
uv sync

# Run the proxy + Admin UI locally
uv run fcc-server
```

## Before you open a pull request

Run the same checks CI runs. The easiest way is the bundled script:

```bash
bash scripts/ci.sh
```

That runs, in order:

| Check | Command | Purpose |
|-------|---------|---------|
| Format | `uv run ruff format --check` | Consistent formatting |
| Lint | `uv run ruff check` | Lint rules |
| Types | `uv run ty check` | Static type checking |
| Tests | `uv run pytest` | Full test suite |

All four must pass before a PR can be merged. You can run them individually
during development, e.g. `uv run pytest tests/api/test_crew.py -q`.

### Project conventions

- **No `# type: ignore` / `# ty: ignore` suppressions.** CI fails on them — fix
  the underlying type instead.
- **Add tests for new behavior.** Crew Mode logic lives under `core/crew/` with
  tests in `tests/api/test_crew.py`; provider logic under `providers/` with
  tests in `tests/`.
- **Keep secrets out of logs.** Anything that can leak from Crew internals
  should go through `core.crew.safety.redact_secrets`.
- **Match the surrounding style.** Logging uses `loguru`; prefer it over `print`
  in library code.

## Reporting bugs / requesting features

Open an issue with clear reproduction steps (provider, client, and the failing
request/response if relevant). For security issues, see
[SECURITY.md](SECURITY.md) instead of opening a public issue.

## License

By contributing, you agree that your contributions are licensed under the
project's [MIT License](LICENSE).
