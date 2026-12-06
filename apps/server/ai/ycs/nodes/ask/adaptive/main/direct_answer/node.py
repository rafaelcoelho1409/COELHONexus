"""LangGraph adapter for corpus-free YCS Ask replies."""
from __future__ import annotations

from . import service


async def direct_answer(state: dict, llm, llm_fast = None) -> dict:
    return await service.direct_answer(state, llm_fast or llm)
