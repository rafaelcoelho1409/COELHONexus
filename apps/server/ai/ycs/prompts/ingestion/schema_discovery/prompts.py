"""Prompt template for discovering a YCS graph schema from sample transcripts."""

from __future__ import annotations
from ... import service

from pathlib import Path

from langchain_core.prompts import ChatPromptTemplate


SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    """Resolve the managed prompt, falling back to its checked-in text."""
    return service.get_system_prompt(
        "coelhonexus.ycs.ingestion.prompt.schema_discovery",
        SYSTEM_PROMPT,
    )


def schema_discovery_prompt() -> ChatPromptTemplate:
    """Build the schema discovery chain with its sample-transcript input."""
    return ChatPromptTemplate.from_messages(
        [
            ("system", get_system_prompt()),
            (
                "human",
                "Sample transcripts:\n\n{samples}\n\nSuggest the best schema:",
            ),
        ]
    )
