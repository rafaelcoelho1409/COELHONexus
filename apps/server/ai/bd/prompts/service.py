"""Local-first prompt catalog and Langfuse-managed prompt resolution for BD."""

from __future__ import annotations
import domains

from pathlib import Path


def get_system_prompt(name: str, fallback: str) -> str:
    """Resolve a deployed text prompt, falling back to the checked-in file."""
    return (
        domains.settings.observability.service.get_langfuse_prompt(
            name,
            app="bd",
            fallback=fallback,
        )
        or fallback
    )


def local_prompt_catalog() -> dict[str, str]:
    """Return every checked-in BD SYSTEM.md under its stable Langfuse name."""
    catalog: dict[str, str] = {}
    PROMPT_ROOT = Path(__file__).parent
    for path in sorted(PROMPT_ROOT.rglob("SYSTEM.md")):
        parts = path.parent.relative_to(PROMPT_ROOT).parts
        feature = parts[0]
        prompt = ".".join(parts[1:]) if len(parts) > 1 else "drafter"
        name = f"coelhonexus.bd.{feature}.prompt.{prompt}"
        catalog[name] = path.read_text(encoding="utf-8").strip()
    return catalog
