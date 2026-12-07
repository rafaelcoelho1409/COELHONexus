"""BD-specific Langfuse tracing and generation metadata."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ... import service as langfuse_service
from .service import trace_node, trace_run

_prompt_reference = langfuse_service._prompt_reference
_available_skills = langfuse_service._available_skills
_loaded_prompts = langfuse_service._loaded_prompts
_loaded_skills = langfuse_service._loaded_skills


def set_prompt_reference(reference: Mapping[str, Any] | None) -> None:
    """Set the managed prompt used by the next BD generation in this task."""
    langfuse_service.set_prompt_reference(reference)


def set_skill_reference(name: str, version: int | None) -> None:
    """Add or remove a skill version from the active BD generation context."""
    langfuse_service.set_skill_reference(name, version)


def generation_attributes() -> dict[str, str | int]:
    """Langfuse OTel fields for the active prompt and skill versions."""
    return langfuse_service.generation_attributes()


__all__ = [
    "generation_attributes",
    "set_prompt_reference",
    "set_skill_reference",
    "trace_node",
    "trace_run",
]
