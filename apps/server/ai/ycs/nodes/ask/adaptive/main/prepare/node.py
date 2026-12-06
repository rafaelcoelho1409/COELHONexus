"""YCS-specific context and channel preparation before research planning."""
from __future__ import annotations

import asyncio

import domains


async def prepare(state: dict, llm, neo4j_graph = None) -> dict:
    """Resolve follow-up context and classify transcript retrieval in parallel."""
    contextualized, classified = await asyncio.gather(
        domains.ycs.ask.rag.adaptive.nodes.contextualize.node.contextualize_question(
            state, llm
        ),
        domains.ycs.ask.rag.adaptive.nodes.classify.node.classify_query(
            state, llm, neo4j_graph
        ),
    )
    return {**contextualized, **classified}
