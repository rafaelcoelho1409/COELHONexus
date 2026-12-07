"""LangGraph adapter for standard and fast transcript-grounded generation."""
from __future__ import annotations
from ......agents.ask.answer import service
from ......agents.ask.answer.fallback_answer import service as fallback_service
from ...... import agents, graphs

from langgraph.runtime import Runtime


async def generate_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Generate a grounded answer or use the configured external-search fallback."""
    mode = str(state.get("mode") or "").casefold()

    async def execute() -> dict:
        context = runtime.context
        if state.get("route") == "external_search":
            return await fallback_service.fallback_answer(
                state,
                context.model,
            )
        answer_model = (
            context.fast_model
            if mode == "fast" and context.fast_model is not None
            else context.model
        )
        answerer = agents.ask.answer.agent.answerer(answer_model)
        return await service.generate_answer(state, context.model, answerer)

    if mode in {"fast", "standard", "deep"}:
        return await graphs.ask.adaptive.progress.run_node("generate", execute)
    return await execute()
