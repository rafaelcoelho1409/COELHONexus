"""YCS transcript-evidence relevance and coverage assessment."""

from ... import service

from pathlib import Path


SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return service.get_system_prompt("coelhonexus.ycs.ask.prompt.grader", SYSTEM_PROMPT)
