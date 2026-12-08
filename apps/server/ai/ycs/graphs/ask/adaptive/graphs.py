"""YCS Ask graph factory kept at the API's established import path."""

from __future__ import annotations

from typing import Any

from . import service


def adaptive_rag_graph(checkpointer: Any | None = None):
    """Build YCS Ask with an independent, transcript-aware node graph."""
    return service.adaptive_ask_graph(checkpointer=checkpointer)
