"""Valkey keys for active, book-scoped BD Ask turns."""

from __future__ import annotations
import domains


def active_turn_key(book_id: str, turn_token: str) -> str:
    return f"coelhonexus:bd:ask:active:{_safe_segment(book_id)}:{_safe_segment(turn_token)}"


def active_turn_pattern(book_id: str) -> str:
    return f"coelhonexus:bd:ask:active:{_safe_segment(book_id)}:*"


def checkpoint_thread_id(turn_id: int) -> str:
    """Stable LangGraph checkpoint identity for one persisted Ask turn."""
    if turn_id <= 0:
        raise ValueError("turn_id must be positive")
    return f"bd-ask-turn:{turn_id}"


def _safe_segment(value: str) -> str:
    if not domains.bd.ask.domain.is_safe_segment(value):
        raise ValueError("book and turn identifiers must be safe path segments")
    return value
