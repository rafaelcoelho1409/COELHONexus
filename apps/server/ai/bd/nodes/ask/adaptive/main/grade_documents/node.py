"""LangGraph node and route selection for BD Ask evidence grading."""

from __future__ import annotations
from . import service
from ...... import graphs

from typing import Literal

from langgraph.runtime import Runtime


async def grade_evidence(
    graph_state: graphs.ask.adaptive.states.AdaptiveAskState,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Grade retrieved evidence under graph progress reporting."""
    return await graphs.service.run_node(
        graphs.service.stream_progress_callback(),
        "grade_documents",
        lambda: service.grade_evidence(graph_state, runtime),
    )


def after_grade(
    graph_state: graphs.ask.adaptive.states.AdaptiveAskState,
) -> Literal["rewrite_query", "generate", "synthesize"]:
    """Retry retrieval only after a valid assessment reports insufficient coverage."""
    if service.retry_available(graph_state):
        return "rewrite_query"
    return "synthesize" if graph_state.get("mode") == "deep" else "generate"
