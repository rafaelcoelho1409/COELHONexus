"""Stable identifiers for persisted YCS Ask conversation resources."""

from __future__ import annotations


def checkpoint_thread_id(turn_id: int) -> str:
    """Stable LangGraph checkpoint identity for one persisted Ask turn."""
    if turn_id <= 0:
        raise ValueError("turn_id must be positive")
    return f"ycs-ask-turn:{turn_id}"
