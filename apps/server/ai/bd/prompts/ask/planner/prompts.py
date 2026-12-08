"""BD planner always works inside one selected book and indexed Distill run."""

from pathlib import Path

from ... import service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return service.get_system_prompt("coelhonexus.bd.ask.prompt.planner", SYSTEM_PROMPT)
