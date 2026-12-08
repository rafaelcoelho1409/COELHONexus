"""LangGraph adapter for corpus-free YCS Ask replies."""

from __future__ import annotations
from . import service
from ...... import graphs

from langgraph.runtime import Runtime


async def direct_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Answer a conversation-only turn under the graph progress contract."""
    return await graphs.ask.adaptive.progress.run_node(
        "direct_answer",
        lambda: service.direct_answer(
            state,
            runtime.context.fast_model or runtime.context.model,
        ),
    )
