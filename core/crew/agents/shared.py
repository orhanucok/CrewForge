"""Shared helpers for Crew Mode agent nodes."""

from __future__ import annotations

import json
from pathlib import Path

from core.crew.safety import redact_secrets
from core.crew.state import CrewState, set_agent_token_usage

CREW_DIR = Path(__file__).resolve().parents[1]


def load_prompt(name: str) -> str:
    """Load a role prompt from the Crew prompts directory."""

    path = CREW_DIR / "prompts" / f"{name}.md"
    return path.read_text(encoding="utf-8")


def load_skills(*names: str) -> str:
    """Load local Crew skill descriptions by folder name."""

    parts: list[str] = []
    for name in names:
        path = CREW_DIR / "skills" / name / "SKILL.md"
        if path.is_file():
            parts.append(path.read_text(encoding="utf-8"))
    return "\n\n".join(parts)


def crew_messages(system_text: str, user_text: str) -> list[dict[str, object]]:
    """Build redacted Anthropic-style messages for a Crew LLM call."""

    return [
        {"role": "system", "content": redact_secrets(system_text)},
        {"role": "user", "content": redact_secrets(user_text)},
    ]


def json_block(value: object) -> str:
    """Serialize JSON-like context for prompts."""

    return redact_secrets(json.dumps(value, ensure_ascii=True, indent=2, default=str))


def apply_usage(
    state: CrewState,
    agent_name: str,
    result: dict[str, object],
) -> None:
    """Copy normalized LLM usage into CrewState."""

    usage = result.get("usage")
    if not isinstance(usage, dict):
        set_agent_token_usage(state, agent_name, -1, -1)
        return
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    set_agent_token_usage(
        state,
        agent_name,
        input_tokens if isinstance(input_tokens, int) else -1,
        output_tokens if isinstance(output_tokens, int) else -1,
    )


def text_result(result: dict[str, object]) -> str:
    """Return sanitized text from a normalized LLM result."""

    text = result.get("text")
    return redact_secrets(text if isinstance(text, str) else "")


def raw_error(result: dict[str, object]) -> str:
    """Return a sanitized adapter error string when available."""

    raw = result.get("raw")
    if not isinstance(raw, dict):
        return ""
    error_type = raw.get("error_type")
    message = raw.get("message")
    if isinstance(error_type, str):
        if isinstance(message, str) and message:
            return redact_secrets(f"{error_type}: {message}")
        return redact_secrets(error_type)
    return ""
