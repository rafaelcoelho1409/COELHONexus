"""LangGraph node wrapper for YCS transcript-grounded generation."""
from __future__ import annotations
import domains
from . import service
from ...... import agents, graphs

from langgraph.runtime import Runtime


async def generate_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Generate a transcript-grounded answer or the configured web fallback."""
    mode = str(state.get("mode") or "").casefold()

    async def execute() -> dict:
        context = runtime.context
        if state.get("route") == "external_search":
            return await domains.ycs.ask.rag.standard.nodes.fallback_answer.node.fallback_answer(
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


async def synthesize_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Synthesize deep-mode sub-question findings into one grounded answer."""
    async def execute() -> dict:
        answerer = agents.ask.answer.agent.answerer()
        return await service.generate_answer(
            state,
            runtime.context.model,
            answerer,
        )

    return await graphs.ask.adaptive.progress.run_node("synthesize", execute)
