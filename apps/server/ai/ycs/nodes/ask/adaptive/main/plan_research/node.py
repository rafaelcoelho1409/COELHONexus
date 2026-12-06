"""YCS deep-research planning adapter."""
from __future__ import annotations

import domains


async def plan_research(state: dict, llm) -> dict:
    return await domains.ycs.ask.rag.adaptive.nodes.plan.node.plan_research(state, llm)
