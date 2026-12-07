"""Compile the YCS adaptive Ask graph from its node adapters."""
from __future__ import annotations
from .. import entities, states, subgraphs
from ..... import nodes

from functools import partial
from typing import Any

from langgraph.graph import END, START, StateGraph


def adaptive_ask_graph(*, checkpointer: Any | None = None):
    """Compile the transcript-aware Ask workflow and its retrieval subgraph."""
    workflow = StateGraph(
        states.AdaptiveAskState,
        context_schema=entities.AskContext,
    )
    retrieval_workflow = subgraphs.retrieval.graphs.retrieval_graph()

    workflow.add_node(
        "direct_answer",
        nodes.ask.adaptive.main.direct_answer.node.direct_answer,
    )
    workflow.add_node(
        "plan_research",
        nodes.ask.adaptive.main.plan_research.node.plan_research,
    )
    workflow.add_node(
        "retrieve_evidence",
        partial(
            nodes.ask.adaptive.main.retrieve_evidence.node.retrieve_evidence,
            retrieval_workflow=retrieval_workflow,
        ),
    )
    workflow.add_node(
        "grade_documents",
        nodes.ask.adaptive.main.grade_documents.node.grade_evidence,
    )
    workflow.add_node(
        "rewrite_query",
        nodes.ask.adaptive.main.rewrite_query.node.rewrite_queries,
    )
    workflow.add_node(
        "generate",
        nodes.ask.adaptive.main.answer_generation.node.generate_answer,
    )
    workflow.add_node(
        "synthesize",
        nodes.ask.adaptive.main.answer_generation.node.synthesize_answer,
    )
    workflow.add_node(
        "critic",
        nodes.ask.adaptive.main.critic.node.verify_answer,
    )
    workflow.add_node(
        "format_citations",
        nodes.ask.adaptive.main.format_citations.node.format_citations,
    )

    workflow.add_edge(START, "plan_research")
    workflow.add_conditional_edges(
        "plan_research",
        nodes.ask.adaptive.main.plan_research.node.route_after_plan,
        {
            "direct_answer": "direct_answer",
            "retrieve_evidence": "retrieve_evidence",
        },
    )
    workflow.add_edge("direct_answer", END)
    workflow.add_conditional_edges(
        "retrieve_evidence",
        nodes.ask.adaptive.main.retrieve_evidence.node.after_retrieval,
        {"grade_documents": "grade_documents"},
    )
    workflow.add_conditional_edges(
        "grade_documents",
        nodes.ask.adaptive.main.grade_documents.node.after_grade,
        {
            "generate": "generate",
            "synthesize": "synthesize",
            "rewrite": "rewrite_query",
        },
    )
    workflow.add_edge("rewrite_query", "retrieve_evidence")
    workflow.add_edge("generate", "critic")
    workflow.add_edge("synthesize", "critic")
    workflow.add_edge("critic", "format_citations")
    workflow.add_edge("format_citations", END)
    return workflow.compile(checkpointer=checkpointer)
