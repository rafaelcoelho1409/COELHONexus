"""Per-invocation context for the YCS Elasticsearch retrieval tool."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots = True)
class RetrievalSession:
    """Keep source retrievers and channel scope pinned for each tool call."""

    retrievers: dict[str, Any]
    channel_ids: list[str] | None = None
