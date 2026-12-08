"""Fallback research-planning prompt for YCS Ask."""

from __future__ import annotations
from ... import service

from pathlib import Path

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    """Resolve the managed fallback-planner prompt with its checked-in fallback."""
    return service.get_system_prompt(
        "coelhonexus.ycs.ask.prompt.fallback_planner",
        SYSTEM_PROMPT,
    )


