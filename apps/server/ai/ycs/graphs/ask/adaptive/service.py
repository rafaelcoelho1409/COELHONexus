"""YCS-specific construction entry point for adaptive Ask."""

from __future__ import annotations

from typing import Any

from . import main


def adaptive_ask_graph(*, checkpointer: Any | None = None):
    """Compile the YCS Ask topology; per-run dependencies arrive as context."""
    return main.graphs.adaptive_ask_graph(checkpointer=checkpointer)
