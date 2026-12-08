"""Evidence-grounded answer policy for BD Ask."""

from pathlib import Path

from ... import service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return service.get_system_prompt("coelhonexus.bd.ask.prompt.answer", SYSTEM_PROMPT)
