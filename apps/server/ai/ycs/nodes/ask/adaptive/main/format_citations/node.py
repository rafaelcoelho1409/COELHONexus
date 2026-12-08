"""LangGraph node wrapper for YCS video citation formatting."""

from __future__ import annotations

from . import domain
from ...... import graphs


async def format_citations(state: dict) -> dict:
    return await graphs.ask.adaptive.progress.run_node(
        "format_citations",
        lambda: domain.format_citations(state),
    )
