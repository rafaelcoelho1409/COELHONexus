"""Per-invocation context for the YCS Qdrant retrieval tool."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots = True)
class RetrievalSession:
    """Keep source retrievers and YCS scope pinned for every tool call."""

    retrievers: dict[str, Any]
    channel_ids: list[str] | None = None
    scope_query: str | None = None
