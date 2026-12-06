"""LangGraph node wrapper for YCS video citation formatting."""
from __future__ import annotations

from . import domain


async def format_citations(state: dict) -> dict:
    return await domain.format_citations(state)
