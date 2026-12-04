"""Minimal .env reader. Values are never printed or logged (PLT-PRIV-004)."""

from __future__ import annotations

import os
from pathlib import Path

from common.config import REPO_ROOT

LLM_KEYS = ("OPENAI_API_BASE", "OPENAI_API_KEY", "MODEL", "FALLBACK_MODEL", "REASONING_EFFORT")


def read_env_file(path: Path | None = None) -> dict[str, str]:
    """Parse KEY=VALUE lines; ignores blanks and comments. Missing file -> {}."""
    path = path or (REPO_ROOT / ".env")
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def llm_settings(env_file: Path | None = None) -> dict[str, str]:
    """LLM settings: process environment wins over .env."""
    file_values = read_env_file(env_file)
    return {key: os.environ.get(key, file_values.get(key, "")) for key in LLM_KEYS}


def use_mock(settings: dict[str, str]) -> bool:
    """Mock LLM when no model or key is configured, or MODEL=mock / MODEL=scripted."""
    model = settings.get("MODEL", "").strip().lower()
    key = settings.get("OPENAI_API_KEY", "").strip()
    return (model in ("", "mock", "scripted")
            or key in ("", "replace-me-with-a-spending-limited-key"))


def use_scripted(settings: dict[str, str]) -> bool:
    """MODEL=scripted: the scripted mock that can call tools (common.testing.scripted_llm)."""
    return settings.get("MODEL", "").strip().lower() == "scripted"


def provider_host() -> str:
    """PLT-PRIV-002: the AI provider host from OPENAI_API_BASE (or the mock)."""
    from urllib.parse import urlparse

    settings = llm_settings()
    if use_mock(settings):
        return "none: offline demo model"
    return urlparse(settings.get("OPENAI_API_BASE") or "").hostname or "unknown"
