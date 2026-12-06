"""Execution-local managed prompt and skill metadata for Langfuse."""

from __future__ import annotations

import json
from contextlib import contextmanager
from collections.abc import Mapping
from contextvars import ContextVar
from typing import Any, Iterator

import infra


_prompt_reference: ContextVar[dict[str, Any] | None] = ContextVar(
    "langfuse_prompt_reference",
    default=None,
)
_available_skills: ContextVar[dict[str, int | None] | None] = ContextVar(
    "langfuse_available_skills",
    default=None,
)
_loaded_prompts: ContextVar[dict[str, int] | None] = ContextVar(
    "langfuse_loaded_prompts",
    default=None,
)
_loaded_skills: ContextVar[dict[str, int] | None] = ContextVar(
    "langfuse_loaded_skills",
    default=None,
)


def set_prompt_reference(reference: Mapping[str, Any] | None) -> None:
    """Set the managed prompt used by the next generation in this task."""
    if not reference:
        _prompt_reference.set(None)
        return
    name = reference.get("name")
    version = reference.get("version")
    if not isinstance(name, str) or not name:
        _prompt_reference.set(None)
        return
    normalized: dict[str, Any] = {"name": name}
    if type(version) is int and version > 0:
        normalized["version"] = version
        loaded = dict(_loaded_prompts.get() or {})
        loaded[name] = version
        _loaded_prompts.set(loaded)
    _prompt_reference.set(normalized)


def set_skill_reference(name: str, version: int | None) -> None:
    """Add or remove a managed skill version from the active generation context."""
    current = dict(_available_skills.get() or {})
    if version is None:
        current.pop(name, None)
    else:
        current[name] = version
    _available_skills.set(current)
    if type(version) is int and version > 0:
        loaded = dict(_loaded_skills.get() or {})
        loaded[name] = version
        _loaded_skills.set(loaded)


def generation_attributes() -> dict[str, str | int]:
    """Return Langfuse OTel fields for active prompt and skill versions."""
    attrs: dict[str, str | int] = {}
    prompt = _prompt_reference.get()
    if prompt:
        attrs[infra.langfuse.keys.OBSERVATION_PROMPT_NAME] = prompt["name"]
        if type(prompt.get("version")) is int:
            attrs[infra.langfuse.keys.OBSERVATION_PROMPT_VERSION] = prompt["version"]
    skills = [
        {"name": name, "version": version}
        for name, version in sorted((_available_skills.get() or {}).items())
    ]
    if skills:
        attrs[infra.langfuse.keys.OBSERVATION_SKILLS_AVAILABLE] = json.dumps(
            skills,
            separators=(",", ":"),
        )
    return attrs


def loaded_asset_metadata(prefix: str) -> dict[str, int]:
    """Return version metadata for managed assets loaded in the current scope."""
    metadata = {
        f"{prefix}.prompt.{name}.version": version
        for name, version in sorted((_loaded_prompts.get() or {}).items())
    }
    metadata.update(
        {
            f"{prefix}.skill.{name}.version": version
            for name, version in sorted((_loaded_skills.get() or {}).items())
        }
    )
    return metadata


@contextmanager
def asset_scope() -> Iterator[None]:
    """Isolate prompt and skill references for one workflow invocation."""
    prompt_token = _prompt_reference.set(None)
    skills_token = _available_skills.set({})
    prompts_token = _loaded_prompts.set({})
    loaded_skills_token = _loaded_skills.set({})
    try:
        yield
    finally:
        _prompt_reference.reset(prompt_token)
        _available_skills.reset(skills_token)
        _loaded_prompts.reset(prompts_token)
        _loaded_skills.reset(loaded_skills_token)
