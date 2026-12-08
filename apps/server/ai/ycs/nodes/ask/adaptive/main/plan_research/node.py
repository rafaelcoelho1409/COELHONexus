"""YCS deep-research planning adapter."""

from __future__ import annotations
from . import service
from ...... import nodes, graphs

from langgraph.runtime import Runtime


async def plan_research(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Resolve YCS transcript context and build its bounded research plan."""

    async def execute() -> dict:
        context = runtime.context
        prepared = await nodes.ask.adaptive.main.prepare.node.prepare(
            state,
            context.model,
            context.neo4j_graph,
        )
        planned = await service.plan_research(
            {**state, **prepared},
            context.model,
        )
        return {**prepared, **planned}

    return await graphs.ask.adaptive.progress.run_node("plan_research", execute)


def route_after_plan(state: dict) -> str:
    """Send conversation turns directly to their corpus-free answer node."""
    if state.get("intent") == "conversation":
        return "direct_answer"
    return "retrieve_evidence"
