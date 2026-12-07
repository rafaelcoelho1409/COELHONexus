"""Local-first YCS prompt resolution and catalog for Langfuse."""
from __future__ import annotations
import domains
from . import keys

import importlib
from pathlib import Path


def get_system_prompt(name: str, fallback: str) -> str:
    """Resolve a managed system prompt with the checked-in text as fallback."""
    return (
        domains.settings.observability.service.get_langfuse_prompt(
            name,
            app="ycs",
            fallback=fallback,
        )
        or fallback
    )


def local_prompt_catalog() -> dict[str, str]:
    """Return checked-in YCS system and Ask RAG prompts under stable names."""
    catalog: dict[str, str] = {}
    PROMPT_ROOT = Path(__file__).parent
    for path in sorted(PROMPT_ROOT.rglob("SYSTEM.md")):
        key = path.parent.relative_to(PROMPT_ROOT).as_posix().replace("/", ".")
        catalog[f"ycs.{key}"] = path.read_text(encoding="utf-8").strip()
    from langchain_core.prompts import SystemMessagePromptTemplate

    for name, (module_name, constant_name) in keys.RAG_PROMPTS.items():
        template = getattr(importlib.import_module(module_name), constant_name)
        system_message = next(
            (
                message
                for message in template.messages
                if isinstance(message, SystemMessagePromptTemplate)
            ),
            None,
        )
        system_text = getattr(
            getattr(system_message, "prompt", None), "template", None
        )
        if not isinstance(system_text, str) or not system_text.strip():
            raise ValueError(f"YCS prompt {name!r} has no static system message")
        catalog[name] = system_text.strip()
    return catalog
