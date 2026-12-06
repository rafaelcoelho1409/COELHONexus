"""Local-first managed skills used by YCS agents."""

from __future__ import annotations

from pathlib import Path

import domains


SKILL_ROOT = Path(__file__).parent
SKILL_PATHS = {
    "query_safety": SKILL_ROOT / "query_safety" / "SKILL.md",
    "ask_planner": SKILL_ROOT / "ask" / "planner" / "SKILL.md",
    "ask_answerer": SKILL_ROOT / "ask" / "answerer" / "SKILL.md",
    "ask_grader": SKILL_ROOT / "ask" / "grader" / "SKILL.md",
    "ask_critic": SKILL_ROOT / "ask" / "critic" / "SKILL.md",
}
LANGFUSE_NAMES = {
    "query_safety": "ycs-query-safety",
    "ask_planner": "ycs-ask-planner",
    "ask_answerer": "ycs-ask-answerer",
    "ask_grader": "ycs-ask-grader",
    "ask_critic": "ycs-ask-critic",
}


def prompt_for(agent_name: str) -> str:
    """Return a managed skill's SKILL.md, or its checked-in local fallback."""
    path = SKILL_PATHS.get(agent_name)
    langfuse_name = LANGFUSE_NAMES.get(agent_name)
    if path is None or langfuse_name is None:
        raise KeyError(f"Unknown YCS skill role: {agent_name}")

    managed = domains.settings.observability.service.get_langfuse_skill_files(
        langfuse_name,
        app="ycs",
    )
    if managed is not None:
        files, _ = managed
        content = files.get("SKILL.md")
        if isinstance(content, str) and content.strip():
            content = content.strip()
            if content.startswith("---\n") and (end := content.find("\n---\n", 4)) >= 0:
                content = content[end + 5 :].strip()
            return content

    if not path.is_file():
        raise FileNotFoundError(f"YCS skill file not found: {path}")
    content = path.read_text(encoding="utf-8").strip()
    if content.startswith("---\n") and (end := content.find("\n---\n", 4)) >= 0:
        content = content[end + 5 :].strip()
    return content
