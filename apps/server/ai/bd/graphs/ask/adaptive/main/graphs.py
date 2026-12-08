"""Compile the root adaptive Ask workflow from its direct nodes."""

from __future__ import annotations
from typing import Any

import domains
from .. import entities, states, subgraphs
from ..... import nodes

from langgraph.graph import END, START, StateGraph


def adaptive_ask_graph(*, checkpointer: Any | None = None):
    """Compile the book-scoped planning, retrieval, and answer workflow."""
    workflow = StateGraph(
        states.AdaptiveAskState,
        context_schema=entities.AskContext,
    )

    def add_node(name, action):
        workflow.add_node(
            name,
            domains.settings.observability.service.trace_bd_node(
                "ask",
                "adaptive",
                name,
                action,
            ),
        )

    add_node(
        "plan_research",
        nodes.ask.adaptive.main.plan_research.node.plan_research,
    )
    add_node(
        "direct_answer",
        nodes.ask.adaptive.main.direct_answer.node.direct_answer,
    )
    # Subgraph
    add_node(
        "retrieve_evidence",
        subgraphs.book_retrieval.graphs.book_retrieval_graph(),
    )
    add_node(
        "grade_documents",
        nodes.ask.adaptive.main.grade_documents.node.grade_evidence,
    )
    add_node(
        "rewrite_query",
        nodes.ask.adaptive.main.rewrite_query.node.rewrite_queries,
    )
    add_node(
        "generate",
        nodes.ask.adaptive.main.answer_generation.node.generate_answer,
    )
    add_node(
        "synthesize",
        nodes.ask.adaptive.main.answer_generation.node.generate_answer,
    )
    add_node(
        "critic",
        nodes.ask.adaptive.main.critic.node.verify_answer,
    )
    add_node(
        "format_citations",
        nodes.ask.adaptive.main.format_citations.node.format_citations,
    )

    workflow.add_edge(START, "plan_research")
    workflow.add_conditional_edges(
        "plan_research",
        nodes.ask.adaptive.main.plan_research.node.route_after_plan,
        {
            "conversation": "direct_answer",
            "book": "retrieve_evidence",
        },
    )
    workflow.add_edge("direct_answer", END)
    workflow.add_edge("retrieve_evidence", "grade_documents")
    workflow.add_conditional_edges(
        "grade_documents",
        nodes.ask.adaptive.main.grade_documents.node.after_grade,
        {
            "rewrite_query": "rewrite_query",
            "generate": "generate",
            "synthesize": "synthesize",
        },
    )
    workflow.add_edge("rewrite_query", "retrieve_evidence")
    workflow.add_edge("generate", "critic")
    workflow.add_edge("synthesize", "critic")
    workflow.add_edge("critic", "format_citations")
    workflow.add_edge("format_citations", END)
    return workflow.compile(checkpointer=checkpointer)
