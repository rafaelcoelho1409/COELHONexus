"""Local-first YCS prompt resolution and catalog for Langfuse."""

from __future__ import annotations

from pathlib import Path

import domains


PROMPT_ROOT = Path(__file__).parent


def get_system_prompt(name: str, fallback: str) -> str:
    """Resolve a managed system prompt with the checked-in text as fallback."""
    return (
        domains.settings.observability.service.get_langfuse_prompt(
            name,
            app="ycs",
            fallback=fallback,
        )
        or fallback
    )


def local_prompt_catalog() -> dict[str, str]:
    """Return checked-in YCS system prompts under stable Langfuse names."""
    catalog: dict[str, str] = {}
    for path in sorted(PROMPT_ROOT.rglob("SYSTEM.md")):
        key = path.parent.relative_to(PROMPT_ROOT).as_posix().replace("/", ".")
        catalog[f"ycs.{key}"] = path.read_text(encoding="utf-8").strip()
    return catalog
