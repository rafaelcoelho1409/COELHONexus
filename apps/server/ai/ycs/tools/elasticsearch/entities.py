"""Per-invocation context for the YCS Elasticsearch retrieval tool."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots = True)
class RetrievalSession:
    """Keep the active retriever and channel scope pinned for each tool call."""

    retriever: Any
    channel_ids: list[str] | None = None
