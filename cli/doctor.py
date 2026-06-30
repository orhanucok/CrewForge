"""Local diagnostics for CrewForge / Free Claude Code installations."""

from __future__ import annotations

import importlib.util
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from api.admin_urls import local_admin_url, local_proxy_root_url
from config.paths import managed_env_path
from config.provider_catalog import PROVIDER_CATALOG, ProviderDescriptor
from config.settings import Settings, get_settings
from core.crew.router import (
    VALID_CREW_SLUGS,
    crew_mode_enabled,
    resolve_role_model,
)


@dataclass(frozen=True, slots=True)
class DoctorCheck:
    """One local diagnostic result."""

    status: str
    title: str
    detail: str


_CREW_ROLES: tuple[str, ...] = (
    "planner",
    "researcher",
    "coder",
    "reviewer",
    "finalizer",
)

_CREW_RESOURCES: tuple[str, ...] = (
    "core/crew/prompts/planner.md",
    "core/crew/prompts/researcher.md",
    "core/crew/prompts/coder.md",
    "core/crew/prompts/reviewer.md",
    "core/crew/prompts/finalizer.md",
    "core/crew/skills/backend/SKILL.md",
    "core/crew/skills/code-review/SKILL.md",
    "core/crew/skills/frontend/SKILL.md",
    "core/crew/skills/provider-adapter/SKILL.md",
    "core/crew/skills/security/SKILL.md",
    "core/crew/skills/testing/SKILL.md",
)


def main() -> int:
    """Run local diagnostics and return a shell-friendly exit code."""

    checks: list[DoctorCheck] = []
    settings = _load_settings(checks)
    checks.extend(_config_checks())
    checks.extend(_command_checks())
    checks.extend(_crew_resource_checks())

    if settings is not None:
        checks.extend(_runtime_checks(settings))
        checks.extend(_provider_checks(settings))
        checks.extend(_crew_checks(settings))

    _print_report(checks)
    return 1 if any(check.status == "fail" for check in checks) else 0


def _load_settings(checks: list[DoctorCheck]) -> Settings | None:
    try:
        settings = get_settings()
    except Exception as exc:
        checks.append(
            DoctorCheck(
                "fail",
                "Settings",
                f"Config could not be loaded: {type(exc).__name__}: {exc}",
            )
        )
        return None

    checks.append(
        DoctorCheck(
            "ok",
            "Settings",
            f"Loaded model '{settings.model}' from env/config.",
        )
    )
    return settings


def _config_checks() -> list[DoctorCheck]:
    env_file = managed_env_path()
    if env_file.is_file():
        return [DoctorCheck("ok", "Config file", f"Found {env_file}")]
    return [
        DoctorCheck(
            "warn",
            "Config file",
            f"{env_file} was not found. Run fcc-init or INSTALL_CREWFORGE.bat.",
        )
    ]


def _command_checks() -> list[DoctorCheck]:
    commands = (
        ("uv", "Required for local development and installer workflows."),
        ("fcc-server", "Starts the local proxy after installation."),
        ("node", "Required by Claude Code and Codex CLI (Node.js)."),
        ("npm", "Required to install Claude Code and Codex CLI."),
        ("claude", "Optional, needed by fcc-claude."),
        ("codex", "Optional, needed by fcc-codex."),
    )
    checks: list[DoctorCheck] = []
    for command, hint in commands:
        resolved = shutil.which(command)
        if resolved:
            checks.append(DoctorCheck("ok", f"Command: {command}", resolved))
        else:
            status = "fail" if command == "uv" else "warn"
            checks.append(DoctorCheck(status, f"Command: {command}", hint))
    return checks


def _runtime_checks(settings: Settings) -> list[DoctorCheck]:
    return [
        DoctorCheck("ok", "Proxy URL", local_proxy_root_url(settings)),
        DoctorCheck("ok", "Admin UI", local_admin_url(settings)),
    ]


def _provider_checks(settings: Settings) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    model_refs = settings.configured_chat_model_refs()
    seen: set[str] = set()
    for ref in model_refs:
        if ref.model_ref in seen:
            continue
        seen.add(ref.model_ref)
        checks.append(_model_ref_check(settings, ref.model_ref, ref.sources))
    return checks


def _model_ref_check(
    settings: Settings,
    model_ref: str,
    sources: tuple[str, ...],
) -> DoctorCheck:
    try:
        provider_id = Settings.parse_provider_type(model_ref)
        provider_model = Settings.parse_model_name(model_ref)
    except ValueError as exc:
        return DoctorCheck(
            "fail",
            f"Model: {model_ref}",
            f"{type(exc).__name__}: {exc}",
        )

    descriptor = PROVIDER_CATALOG.get(provider_id)
    if descriptor is None:
        return DoctorCheck(
            "fail",
            f"Model: {model_ref}",
            f"Unknown provider '{provider_id}'.",
        )

    credential = _credential_status(settings, descriptor)
    title = f"Model: {model_ref}"
    source_text = ", ".join(sources)
    detail = f"{provider_id}/{provider_model} from {source_text}. {credential.detail}"
    return DoctorCheck(credential.status, title, detail)


def _credential_status(
    settings: Settings,
    descriptor: ProviderDescriptor,
) -> DoctorCheck:
    if descriptor.static_credential is not None or "local" in descriptor.capabilities:
        return DoctorCheck(
            "ok", "credential", "Local provider does not need an API key."
        )

    attr = descriptor.credential_attr
    env_name = descriptor.credential_env or "provider API key"
    value = getattr(settings, attr, "") if attr else ""
    if isinstance(value, str) and value.strip():
        return DoctorCheck("ok", "credential", f"{env_name} is configured.")
    return DoctorCheck("warn", "credential", f"{env_name} is not configured.")


def _crew_resource_checks() -> list[DoctorCheck]:
    root = Path(__file__).resolve().parents[1]
    missing = [
        resource for resource in _CREW_RESOURCES if not (root / resource).is_file()
    ]
    if missing:
        return [
            DoctorCheck(
                "fail",
                "Crew resources",
                "Missing packaged resources: " + ", ".join(missing),
            )
        ]
    return [
        DoctorCheck(
            "ok",
            "Crew resources",
            f"{len(_CREW_RESOURCES)} prompt/skill files are present.",
        )
    ]


def _crew_checks(settings: Settings) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    enabled = crew_mode_enabled(settings)
    checks.append(
        DoctorCheck(
            "ok" if enabled else "warn",
            "Crew Mode",
            "Enabled" if enabled else "Disabled by CREW_ENABLED=false.",
        )
    )

    langgraph_status = "ok" if importlib.util.find_spec("langgraph.graph") else "fail"
    checks.append(
        DoctorCheck(
            langgraph_status,
            "LangGraph",
            "Installed" if langgraph_status == "ok" else "Missing langgraph package.",
        )
    )
    checks.append(
        DoctorCheck(
            "ok",
            "Crew models",
            ", ".join(sorted(VALID_CREW_SLUGS)),
        )
    )

    checks.extend(
        DoctorCheck(
            "ok",
            f"Crew role: {role}",
            resolve_role_model(settings, role),
        )
        for role in _CREW_ROLES
    )
    return checks


def _print_report(checks: Iterable[DoctorCheck]) -> None:
    rows = list(checks)
    print("CrewForge Doctor")
    print("================")
    for check in rows:
        marker = _marker(check.status)
        print(f"{marker} {check.title}: {check.detail}")

    totals = dict.fromkeys(("ok", "warn", "fail"), 0)
    for check in rows:
        totals[check.status] = totals.get(check.status, 0) + 1

    print("")
    print(
        "Summary: "
        f"{totals.get('ok', 0)} ok, "
        f"{totals.get('warn', 0)} warning, "
        f"{totals.get('fail', 0)} failed"
    )
    if totals.get("fail", 0):
        print("Next step: fix failed checks, then run crewforge-doctor again.")
    elif totals.get("warn", 0):
        print(
            "Next step: warnings are optional, but fixing them improves first-run UX."
        )
    else:
        print("Next step: start the proxy with START_CREWFORGE.bat or fcc-server.")


def _marker(status: str) -> str:
    if status == "ok":
        return "[OK]"
    if status == "warn":
        return "[WARN]"
    return "[FAIL]"
