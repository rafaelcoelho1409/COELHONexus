"""Compile Ask's shared indexed and optional external retrieval workflow."""

from __future__ import annotations
from . import states
from ... import entities
from ...... import nodes

from langgraph.graph import END, START, StateGraph


def book_retrieval_graph():
    """Compile Ask's shared indexed and optional external retrieval workflow."""
    workflow = StateGraph(
        states.BookRetrievalState,
        context_schema = entities.AskContext,
    )
    workflow.add_node(
        "prepare_retrieval",
        nodes.ask.adaptive.subgraphs.book_retrieval.prepare.node.prepare_retrieval,
    )
    workflow.add_node(
        "elasticsearch",
        nodes.ask.adaptive.subgraphs.book_retrieval.elasticsearch.node.retrieve,
    )
    workflow.add_node(
        "qdrant",
        nodes.ask.adaptive.subgraphs.book_retrieval.qdrant.node.retrieve,
    )
    workflow.add_node(
        "neo4j",
        nodes.ask.adaptive.subgraphs.book_retrieval.neo4j.node.retrieve,
    )
    workflow.add_node(
        "web_search",
        nodes.ask.adaptive.subgraphs.book_retrieval.web_search.node.retrieve,
    )
    workflow.add_node(
        "fuse_evidence",
        nodes.ask.adaptive.subgraphs.book_retrieval.fuse.node.fuse_evidence,
    )

    workflow.add_edge(START, "prepare_retrieval")
    workflow.add_edge("prepare_retrieval", "elasticsearch")
    workflow.add_edge("prepare_retrieval", "qdrant")
    workflow.add_edge("prepare_retrieval", "neo4j")
    workflow.add_edge("prepare_retrieval", "web_search")
    workflow.add_edge(
        ["elasticsearch", "qdrant", "neo4j", "web_search"],
        "fuse_evidence",
    )
    workflow.add_edge("fuse_evidence", END)
    return workflow.compile()
