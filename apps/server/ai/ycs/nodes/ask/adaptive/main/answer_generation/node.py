"""LangGraph node wrapper for YCS transcript-grounded generation."""
from __future__ import annotations

from . import service


async def generate_answer(state: dict, llm, structured_answerer=None) -> dict:
    return await service.generate_answer(state, llm, structured_answerer)
