"""Per-invocation context for the YCS Qdrant retrieval tool."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots = True)
class RetrievalSession:
    """Keep the SmartRetriever and YCS scope pinned for every tool call."""

    retriever: Any
    channel_ids: list[str] | None = None
    scope_query: str | None = None
