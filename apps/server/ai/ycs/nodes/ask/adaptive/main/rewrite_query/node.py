"""LangGraph adapter for bounded YCS transcript query rewrites."""
from __future__ import annotations

from . import service


async def rewrite_queries(state: dict, llm, max_queries: int = 4) -> dict:
    return await service.rewrite_queries(state, llm, max_queries)
