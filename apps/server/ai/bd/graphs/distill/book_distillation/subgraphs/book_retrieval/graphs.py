"""Compile the bounded Search MCP research workflow."""

from __future__ import annotations
from ... import entities, states
from ...... import nodes

from langgraph.graph import END, START, StateGraph


def book_retrieval_graph():
    """Compile Distill's bounded external web-search workflow."""
    workflow = StateGraph(
        states.DistillRunState, context_schema=entities.DistillDependencies
    )
    workflow.add_node(
        "prepare_retrieval",
        nodes.distill.book_distillation.subgraphs.book_retrieval.prepare.node.prepare_retrieval,
    )
    workflow.add_node(
        "web_search",
        nodes.distill.book_distillation.subgraphs.book_retrieval.web_search.node.web_search_retrieval,
    )
    workflow.add_node(
        "persist_search_results",
        nodes.distill.book_distillation.subgraphs.book_retrieval.persist_search_results.node.persist_search_results,
    )
    workflow.add_edge(START, "prepare_retrieval")
    workflow.add_edge("prepare_retrieval", "web_search")
    workflow.add_edge("web_search", "persist_search_results")
    workflow.add_edge("persist_search_results", END)
    return workflow.compile()
