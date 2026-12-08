"""LangGraph adapter for YCS deep-research confidence assessment."""

from __future__ import annotations
from . import service
from ...... import agents, graphs

from langgraph.runtime import Runtime


async def verify_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Review grounded claims and preserve explicit skip outcomes."""
    mode = str(state.get("mode") or "").casefold()
    if (
        state.get("route") == "external_search"
        or state.get("intent") == "external_search"
    ):

        async def skip_external_answer() -> dict:
            return {
                "verification_status": "skipped_external_search",
                "verification_reasoning": (
                    "The YCS evidence critic reviews transcript claims, so it does not "
                    "review answers routed to external search."
                ),
            }

        return await graphs.ask.adaptive.progress.run_node(
            "critic", skip_external_answer
        )

    if state.get("generation_error_type"):

        async def skip_generation_error() -> dict:
            return {
                "grounded": False,
                "confidence_score": 0.0,
                "verification_status": "answer_generation_unavailable",
                "citations": [],
                "evidence_ids": [],
            }

        return await graphs.ask.adaptive.progress.run_node(
            "critic", skip_generation_error
        )

    if not state.get("generation_claims"):

        async def skip_empty_answer() -> dict:
            return {
                "verification_status": "skipped_no_claims",
                "verification_reasoning": (
                    "No structured transcript claims were generated for review."
                ),
            }

        return await graphs.ask.adaptive.progress.run_node("critic", skip_empty_answer)

    async def execute() -> dict:
        context = runtime.context
        critic_model = (
            context.fast_model
            if mode == "fast" and context.fast_model is not None
            else context.model
        )
        structured_critic = agents.ask.critic.agent.critic(critic_model)
        return await service.verify_answer(
            state,
            context.model,
            structured_critic,
        )

    if mode in {"fast", "standard", "deep"}:
        return await graphs.ask.adaptive.progress.run_node("critic", execute)
    return await execute()
