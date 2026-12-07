"""LangGraph node and route selection for YCS transcript evidence grading."""
from __future__ import annotations
from . import service
from ...... import agents, graphs

from typing import Literal

from langgraph.runtime import Runtime


async def grade_evidence(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Grade transcript evidence with the configured YCS grading agent."""
    if state.get("route") == "external_search":
        return {}

    async def execute() -> dict:
        structured_grader = agents.ask.grader.agent.grader()
        return await service.grade_evidence(
            state,
            runtime.context.grader,
            structured_grader,
        )

    mode = str(state.get("mode") or "").casefold()
    if mode in {"fast", "standard", "deep"}:
        return await graphs.ask.adaptive.progress.run_node(
            "grade_documents",
            execute,
        )
    return await execute()


def after_grade(state: dict) -> Literal["rewrite", "generate", "synthesize"]:
    """Choose the bounded retry or answer path after grading evidence."""
    mode = str(state.get("mode") or "standard").casefold()
    if state.get("route") == "external_search":
        return "generate"
    if mode == "fast":
        return "generate"
    if mode in {"standard", "deep"}:
        max_retries = graphs.ask.adaptive.params.MAX_RETRIEVAL_RETRIES
        if service.retry_available(state, max_retries):
            return "rewrite"
        return "synthesize" if mode == "deep" else "generate"
    if state.get("documents"):
        return "synthesize" if mode == "deep" else "generate"
    max_retries = graphs.ask.adaptive.params.MAX_RETRIEVAL_RETRIES
    if state.get("retry_count", 0) < max_retries:
        return "rewrite"
    return "synthesize" if mode == "deep" else "generate"
