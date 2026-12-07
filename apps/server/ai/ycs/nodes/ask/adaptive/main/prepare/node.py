"""LangGraph adapter for YCS conversation and scope preparation."""
from __future__ import annotations
from . import service


async def prepare(state: dict, llm, neo4j_graph = None) -> dict:
    """Resolve follow-up context and channel scope before planning."""
    return await service.prepare(state, llm, neo4j_graph)
