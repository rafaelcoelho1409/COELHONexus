"""Compile the YCS adaptive Ask graph."""
from __future__ import annotations

from typing import Any

import domains

from .. import params, states
from . import progress
from ..... import agents, nodes

from langgraph.graph import END, START, StateGraph


def adaptive_ask_graph(
    *,
    retriever: Any,
    grader: Any,
    model: Any,
    checkpointer: Any | None = None,
    neo4j_graph: Any | None = None,
    fast_model: Any | None = None,
):
    """Build the adaptive Ask graph with YCS transcript and channel services.

    Every mode follows one plan → retrieve → grade → answer → review path.
    YCS retains its own transcript retriever, channel scope, and video citations.
    """
    workflow = StateGraph(states.AdaptiveAskState)

    async def prepare(state: states.AdaptiveAskState) -> dict:
        return await nodes.ask.adaptive.main.prepare.node.prepare(
            state, model, neo4j_graph
        )

    async def direct_answer(state: states.AdaptiveAskState) -> dict:
        return await nodes.ask.adaptive.main.direct_answer.node.direct_answer(
            state, model, fast_model
        )

    async def retrieve(state: states.AdaptiveAskState) -> dict:
        return await nodes.ask.adaptive.main.retrieve.node.retrieve(state, retriever)

    async def grade_documents(state: states.AdaptiveAskState) -> dict:
        mode = str(state.get("mode") or "").casefold()
        async def execute() -> dict:
            structured_grader = agents.ask.grader.agent.grader(model)
            return await nodes.ask.adaptive.main.grade_documents.node.grade_evidence(
                state, grader, structured_grader
            )

        if mode in {"fast", "standard", "deep"}:
            return await progress.run_node("grade_documents", execute)
        return await execute()

    async def rewrite_query(state: states.AdaptiveAskState) -> dict:
        async def execute() -> dict:
            return await nodes.ask.adaptive.main.rewrite_query.node.rewrite_queries(
                state, model, params.MAX_REWRITE_QUERIES
            )

        if str(state.get("mode") or "").casefold() in {"standard", "deep"}:
            return await progress.run_node("rewrite_query", execute)
        return await execute()

    async def generate(state: states.AdaptiveAskState) -> dict:
        mode = str(state.get("mode") or "").casefold()
        async def execute() -> dict:
            structured_answerer = agents.ask.answer.agent.answerer(model)
            return await nodes.ask.adaptive.main.answer_generation.node.generate_answer(
                state, model, structured_answerer
            )

        if mode in {"fast", "standard", "deep"}:
            return await progress.run_node("generate", execute)
        return await execute()

    async def fallback_answer(state: states.AdaptiveAskState) -> dict:
        return await domains.ycs.ask.rag.standard.nodes.fallback_answer.node.fallback_answer(
            state, model
        )

    async def plan_research(state: states.AdaptiveAskState) -> dict:
        return await nodes.ask.adaptive.main.plan_research.node.plan_research(
            state, model
        )

    async def web_search(state: states.AdaptiveAskState) -> dict:
        return await nodes.ask.adaptive.main.web_search.node.search_external(state)

    async def synthesize(state: states.AdaptiveAskState) -> dict:
        async def execute() -> dict:
            structured_answerer = agents.ask.answer.agent.answerer(model)
            return await nodes.ask.adaptive.main.answer_generation.node.generate_answer(
                state, model, structured_answerer
            )

        return await progress.run_node("synthesize", execute)

    async def critic(state: states.AdaptiveAskState) -> dict:
        mode = str(state.get("mode") or "").casefold()
        async def execute() -> dict:
            structured_critic = agents.ask.critic.agent.critic(model)
            return await nodes.ask.adaptive.main.critic.node.verify_answer(
                state, model, structured_critic
            )

        if mode in {"fast", "standard", "deep"}:
            return await progress.run_node("critic", execute)
        return await execute()

    workflow.add_node("prepare", prepare)
    workflow.add_node("direct_answer", direct_answer)
    workflow.add_node("retrieve", retrieve)
    workflow.add_node("grade_documents", grade_documents)
    workflow.add_node("rewrite_query", rewrite_query)
    workflow.add_node("generate", generate)
    workflow.add_node("fallback_answer", fallback_answer)
    workflow.add_node(
        "format_citations",
        nodes.ask.adaptive.main.format_citations.node.format_citations,
    )
    workflow.add_node("plan_research", plan_research)
    workflow.add_node("web_search", web_search)
    workflow.add_node("synthesize", synthesize)
    workflow.add_node("critic", critic)

    workflow.add_edge(START, "prepare")
    workflow.add_edge("prepare", "plan_research")
    workflow.add_conditional_edges(
        "plan_research",
        _route_after_plan,
        {
            "direct_answer": "direct_answer",
            "retrieve": "retrieve",
            "web_search": "web_search",
        },
    )
    workflow.add_edge("direct_answer", END)
    workflow.add_edge("web_search", "fallback_answer")
    workflow.add_edge("retrieve", "grade_documents")
    workflow.add_conditional_edges(
        "grade_documents",
        _route_after_grade,
        {
            "generate": "generate",
            "synthesize": "synthesize",
            "rewrite": "rewrite_query",
            "fallback": "fallback_answer",
        },
    )
    workflow.add_edge("rewrite_query", "retrieve")
    workflow.add_edge("generate", "critic")
    workflow.add_edge("synthesize", "critic")
    workflow.add_edge("fallback_answer", "format_citations")
    workflow.add_edge("format_citations", END)
    workflow.add_edge("critic", "format_citations")
    return workflow.compile(checkpointer=checkpointer)


def _route_after_plan(state: states.AdaptiveAskState) -> str:
    if state.get("route") == "external_search":
        return "web_search"
    if state.get("intent") == "conversation":
        return "direct_answer"
    return "retrieve"


def _route_after_grade(
    state: states.AdaptiveAskState,
) -> str:
    mode = str(state.get("mode") or "standard").casefold()
    # Fast runs once. Standard and Deep follow BD's bounded coverage retry gate.
    if mode == "fast":
        return "generate"
    if mode in {"standard", "deep"}:
        if nodes.ask.adaptive.main.grade_documents.service.retry_available(
            state,
            params.MAX_RETRIEVAL_RETRIES,
        ):
            return "rewrite"
        return "synthesize" if mode == "deep" else "generate"
    if state.get("documents"):
        return "synthesize" if mode == "deep" else "generate"
    if state.get("retry_count", 0) < params.MAX_RETRIEVAL_RETRIES:
        return "rewrite"
    return "synthesize" if mode == "deep" else "fallback"
