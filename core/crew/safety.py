"""Safety helpers for Crew Mode prompts, paths, JSON, and patches."""

from __future__ import annotations

import json
import re
from pathlib import Path, PureWindowsPath

from core.crew.state import CrewState, add_error

REPO_ROOT = Path(__file__).resolve().parents[2]

# Assignments like API_KEY=..., TOKEN: ..., SECRET=..., PASSWORD=... (quoted or not).
_SECRET_ASSIGNMENT_RE = re.compile(
    r"\b([A-Z0-9_]*(?:API_KEY|ACCESS_KEY|SECRET|TOKEN|PASSWORD|PASSWD))"
    r"(\s*[:=]\s*)[\"']?[^\s\"']+[\"']?",
    re.IGNORECASE,
)
# Generic OpenAI-style keys (also covers OpenRouter sk-or-..., DeepSeek, etc.).
_OPENAI_STYLE_SECRET_RE = re.compile(r"\bsk-[A-Za-z0-9_-]+")
# Provider-specific bare tokens that appear without an assignment.
_PROVIDER_TOKEN_RE = re.compile(
    r"\b(?:nvapi-|gsk_|fw_|csk-|xai-|r8_)[A-Za-z0-9_-]{6,}",
)
# Google AI Studio / Gemini keys.
_GOOGLE_KEY_RE = re.compile(r"\bAIza[A-Za-z0-9_-]{10,}")
_BEARER_SECRET_RE = re.compile(
    r"\b(Bearer)\s+([A-Za-z0-9._~+/=-]{8,})",
    re.IGNORECASE,
)


SAFE_JSON_FALLBACKS: dict[str, dict[str, object]] = {
    "planner": {
        "task_type": "unknown",
        "summary": "Planner output could not be parsed.",
        "plan_steps": [],
        "files_to_inspect": [],
        "risks": ["Planner JSON parse failed."],
    },
    "researcher": {
        "relevant_files": [],
        "integration_points": [],
        "constraints": ["Researcher JSON parse failed."],
        "notes": ["Researcher output could not be parsed."],
    },
    "coder": {
        "files_to_modify": [],
        "patch": "",
        "notes": ["Coder output could not be parsed."],
    },
    "reviewer": {
        "blocking_issues": ["Reviewer JSON parse failed."],
        "non_blocking_suggestions": [],
        "approved": False,
        "required_tests": [],
    },
    "finalizer": {
        "summary": "Finalizer output could not be parsed.",
        "changed_files": [],
        "patch": "",
        "tests_to_run": [],
        "known_limitations": ["Finalizer JSON parse failed."],
    },
}


def redact_secrets(text: str) -> str:
    """Redact likely secrets from text before it leaves Crew internals."""

    redacted = _SECRET_ASSIGNMENT_RE.sub(r"\1\2<redacted>", text)
    redacted = _BEARER_SECRET_RE.sub(r"\1 <redacted>", redacted)
    redacted = _GOOGLE_KEY_RE.sub("<redacted>", redacted)
    redacted = _PROVIDER_TOKEN_RE.sub("<redacted>", redacted)
    return _OPENAI_STYLE_SECRET_RE.sub("sk-<redacted>", redacted)


def validate_file_path(path: str) -> bool:
    """Return whether a relative path resolves inside the repository root."""

    if not path:
        return False
    if path.startswith(("/", "\\", "~")):
        return False
    if ":" in path:
        return False
    if Path(path).is_absolute() or PureWindowsPath(path).is_absolute():
        return False

    normalized = path.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return False

    repo_root = REPO_ROOT.resolve()
    try:
        resolved = (repo_root / normalized).resolve()
        resolved.relative_to(repo_root)
    except ValueError:
        return False
    return True


def safe_parse_json(text: str, agent_name: str, state: CrewState) -> dict[str, object]:
    """Parse agent JSON output with agent-specific fallback structures."""

    candidate = _json_candidate(text)
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        add_error(
            state,
            redact_secrets(f"{agent_name} JSON parse failed; using fallback output."),
        )
        return _fallback_for(agent_name)

    if isinstance(parsed, dict):
        return {str(key): value for key, value in parsed.items()}

    add_error(
        state,
        redact_secrets(f"{agent_name} JSON output was not an object; using fallback."),
    )
    return _fallback_for(agent_name)


def extract_unified_diff(text: str) -> str | None:
    """Extract a unified diff from plain or fenced model output."""

    clean = text.strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        clean = "\n".join(lines).strip()

    start = clean.find("--- ")
    if start < 0:
        return None
    patch = clean[start:].strip()
    return patch if is_unified_diff(patch) else None


def is_unified_diff(patch: str) -> bool:
    """Return whether text has the minimal shape of a unified diff."""

    clean = patch.strip()
    return clean.startswith("--- ") and "\n+++ " in clean and "\n@@" in clean


def extract_patch_files(patch: str) -> tuple[list[str], list[str]]:
    """Return valid and invalid relative paths referenced by a unified diff."""

    files: list[str] = []
    invalid: list[str] = []
    for line in patch.splitlines():
        if not (line.startswith("--- ") or line.startswith("+++ ")):
            continue
        raw_path = line[4:].strip().split("\t", 1)[0].split(" ", 1)[0]
        if raw_path == "/dev/null":
            continue
        path = _strip_diff_prefix(raw_path)
        if validate_file_path(path):
            if path not in files:
                files.append(path)
        elif path not in invalid:
            invalid.append(path)
    return files, invalid


def _json_candidate(text: str) -> str:
    clean = text.strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        clean = "\n".join(lines).strip()

    if clean.startswith("{") and clean.endswith("}"):
        return clean

    start = clean.find("{")
    end = clean.rfind("}")
    if start >= 0 and end > start:
        return clean[start : end + 1]
    return clean


def _fallback_for(agent_name: str) -> dict[str, object]:
    fallback = SAFE_JSON_FALLBACKS.get(
        agent_name,
        {
            "summary": f"{agent_name} output could not be parsed.",
            "errors": [f"{agent_name} JSON parse failed."],
        },
    )
    return {
        key: list(value) if isinstance(value, list) else value
        for key, value in fallback.items()
    }


def _strip_diff_prefix(path: str) -> str:
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path
