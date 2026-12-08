"""Valkey keys for BD Distill MCP tools."""

from __future__ import annotations


def web_search_rate_limit_key(minute: int) -> str:
    """Shared fixed-window counter for external web searches."""
    return f"coelhonexus:bd:distill:web-search:rate-limit:{minute}"
