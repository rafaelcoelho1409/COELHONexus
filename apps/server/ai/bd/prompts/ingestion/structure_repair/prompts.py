"""Prompt text for the structure-repair role."""

from pathlib import Path

from ... import service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return service.get_system_prompt(
        "coelhonexus.bd.ingestion.prompt.structure_repair", SYSTEM_PROMPT
    )
