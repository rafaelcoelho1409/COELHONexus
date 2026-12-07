"""Prompt text for source-image verification of proposed text patches."""

from pathlib import Path

from ... import service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return service.get_system_prompt(
        "bd.ingestion.text_patch_verifier", SYSTEM_PROMPT
    )
