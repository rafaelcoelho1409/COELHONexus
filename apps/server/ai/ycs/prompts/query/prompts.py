"""Prompt text for the YCS Query assistant."""

from pathlib import Path

from .. import service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    """Keep checked-in query safety rules active with managed prompts."""
    managed = service.get_system_prompt(
        "coelhonexus.ycs.query.prompt.drafter", SYSTEM_PROMPT
    )
    if managed == SYSTEM_PROMPT:
        return SYSTEM_PROMPT
    return (
        f"{managed.rstrip()}\n\nMandatory checked-in YCS Query policy:\n{SYSTEM_PROMPT}"
    )
