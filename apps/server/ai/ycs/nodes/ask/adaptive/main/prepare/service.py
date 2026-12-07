"""Resolve conversation context and classify YCS retrieval intent."""
from __future__ import annotations
import ai

import asyncio


async def prepare(state: dict, llm, neo4j_graph = None) -> dict:
    """Resolve follow-up context and channel scope concurrently."""
    contextualized, classified = await asyncio.gather(
        ai.ycs.nodes.ask.adaptive.main.prepare.contextualize.service.contextualize_question(
            state, llm
        ),
        ai.ycs.nodes.ask.adaptive.main.prepare.classify.service.classify_query(
            state, llm, neo4j_graph
        ),
    )
    return {**contextualized, **classified}
