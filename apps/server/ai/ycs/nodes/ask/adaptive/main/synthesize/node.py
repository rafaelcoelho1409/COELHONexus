"""LangGraph adapter for deep-mode transcript-grounded answer synthesis."""
from __future__ import annotations
from ......agents.ask.answer import service
from ...... import agents, graphs

from langgraph.runtime import Runtime


async def synthesize_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Synthesize deep-mode findings into one grounded answer."""

    async def execute() -> dict:
        answerer = agents.ask.answer.agent.answerer()
        return await service.generate_answer(
            state,
            runtime.context.model,
            answerer,
        )

    return await graphs.ask.adaptive.progress.run_node("synthesize", execute)
