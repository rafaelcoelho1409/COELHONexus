"""Prompt text for YCS transcript graph extraction and schema discovery."""
from __future__ import annotations

from pathlib import Path

from langchain_core.prompts import ChatPromptTemplate

SYSTEM_PROMPT = (Path(__file__).parent / "SYSTEM.md").read_text(encoding = "utf-8").strip()
SCHEMA_DISCOVERY_SYSTEM_PROMPT = (
    Path(__file__).parent / "schema_discovery" / "SYSTEM.md"
).read_text(encoding="utf-8").strip()


def schema_discovery_prompt() -> ChatPromptTemplate:
    """Build the schema discovery chain with an optional managed system prompt."""
    from ... import service

    system_prompt = service.get_system_prompt(
        "ycs.rag.graph_extractor.schema_discovery",
        SCHEMA_DISCOVERY_SYSTEM_PROMPT,
    )
    return ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        (
            "human",
            "Sample transcripts:\n\n{samples}\n\nSuggest the best schema:",
        ),
    ])
