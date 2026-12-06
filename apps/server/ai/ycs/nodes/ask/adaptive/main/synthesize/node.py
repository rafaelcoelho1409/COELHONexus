"""LangGraph adapter for YCS deep-research synthesis."""
from __future__ import annotations

import domains


async def synthesize(state: dict, llm) -> dict:
    return await domains.ycs.ask.rag.adaptive.nodes.synthesize.node.synthesize(
        state, llm
    )
