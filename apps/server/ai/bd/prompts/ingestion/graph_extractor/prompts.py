"""Prompt text for the BD Docling Graph extractor."""

from pathlib import Path

from ... import service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return service.get_system_prompt(
        "bd.ingestion.graph_extractor", SYSTEM_PROMPT
    )
