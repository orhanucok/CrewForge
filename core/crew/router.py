"""Crew Mode model routing helpers."""

from __future__ import annotations

from typing import Any

from core.crew.safety import validate_file_path

__all__ = (
    "VALID_CREW_SLUGS",
    "crew_mode_enabled",
    "invalid_crew_model_message",
    "is_crew_model",
    "is_crew_prefixed_model",
    "resolve_role_model",
    "validate_file_path",
)

VALID_CREW_SLUGS: frozenset[str] = frozenset(
    {
        "crew/auto",
        "crew/feature",
        "crew/bugfix",
        "crew/review",
    }
)

_ROLE_MODEL_ATTRS: dict[str, str] = {
    "planner": "model_crew_planner",
    "researcher": "model_crew_researcher",
    "coder": "model_crew_coder",
    "lead_coder": "model_crew_coder",
    "reviewer": "model_crew_reviewer",
    "finalizer": "model_crew_finalizer",
}


def is_crew_model(slug: str) -> bool:
    """Return whether a slug is a supported Crew Mode pseudo-model."""

    return slug in VALID_CREW_SLUGS


def is_crew_prefixed_model(slug: str) -> bool:
    """Return whether a slug is reserved for Crew Mode."""

    return slug.startswith("crew/")


def crew_mode_enabled(settings: Any) -> bool:
    """Return whether Crew Mode is enabled in settings."""

    return bool(getattr(settings, "crew_enabled", True))


def resolve_role_model(settings: Any, role: str) -> str:
    """Return the configured model for a Crew role, falling back to MODEL."""

    attr = _ROLE_MODEL_ATTRS.get(role, "")
    role_model = getattr(settings, attr, None) if attr else None
    if isinstance(role_model, str) and role_model.strip():
        return role_model
    return str(getattr(settings, "model", ""))


def invalid_crew_model_message(slug: str) -> str:
    """Return a clean invalid model message for unsupported Crew slugs."""

    supported = ", ".join(sorted(VALID_CREW_SLUGS))
    return f"Invalid Crew Mode model '{slug}'. Supported Crew models: {supported}."
