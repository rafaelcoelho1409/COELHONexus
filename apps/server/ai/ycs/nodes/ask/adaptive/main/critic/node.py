"""LangGraph adapter for YCS deep-research confidence assessment."""
from __future__ import annotations

from . import service


async def verify_answer(state: dict, llm, structured_critic=None) -> dict:
    return await service.verify_answer(state, llm, structured_critic)
