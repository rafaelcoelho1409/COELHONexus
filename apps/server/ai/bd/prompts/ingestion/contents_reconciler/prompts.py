"""Load the contents-reconciliation instruction from the adjacent prompt file."""

from pathlib import Path

from ai.bd.prompts import service as prompt_service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return prompt_service.get_system_prompt(
        "bd.ingestion.contents_reconciler", SYSTEM_PROMPT
    )
