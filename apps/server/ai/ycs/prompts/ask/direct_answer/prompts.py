"""Corpus-free YCS Ask direct-answer system prompt."""

from ... import service

from pathlib import Path


SYSTEM_PROMPT = (Path(__file__).parent / "SYSTEM.md").read_text(
    encoding="utf-8"
).strip()


def get_system_prompt() -> str:
    """Resolve the managed prompt with the checked-in text as fallback."""
    return service.get_system_prompt(
        "coelhonexus.ycs.ask.prompt.direct_answer",
        SYSTEM_PROMPT,
    )
