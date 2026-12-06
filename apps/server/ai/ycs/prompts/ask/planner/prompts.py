"""YCS planner scopes research to selected transcript channels."""

from pathlib import Path

from ai.ycs.prompts import service as prompt_service

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return prompt_service.get_system_prompt("ycs.ask.planner", SYSTEM_PROMPT)
