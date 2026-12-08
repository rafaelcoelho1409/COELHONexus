"""LangGraph adapter for bounded YCS transcript query rewrites."""

from __future__ import annotations
from . import service
from ...... import graphs

from langgraph.runtime import Runtime


async def rewrite_queries(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Rewrite transcript queries when Standard or Deep evidence is weak."""

    async def execute() -> dict:
        return await service.rewrite_queries(
            state,
            runtime.context.model,
            graphs.ask.adaptive.params.MAX_REWRITE_QUERIES,
        )

    if str(state.get("mode") or "").casefold() in {"standard", "deep"}:
        return await graphs.ask.adaptive.progress.run_node("rewrite_query", execute)
    return await execute()
