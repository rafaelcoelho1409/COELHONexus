"""Compile Ask's parallel transcript and optional web retrieval workflow."""

from __future__ import annotations
from . import states
from ... import entities
from ...... import nodes

from langgraph.graph import END, START, StateGraph


def retrieval_graph():
    """Build the source-by-source retrieval graph used by YCS Ask."""
    workflow = StateGraph(
        states.RetrievalState,
        context_schema=entities.AskContext,
    )
    workflow.add_node(
        "prepare_retrieval",
        nodes.ask.adaptive.subgraphs.retrieval.prepare.node.prepare_retrieval,
    )
    workflow.add_node(
        "elasticsearch",
        nodes.ask.adaptive.subgraphs.retrieval.elasticsearch.node.retrieve,
    )
    workflow.add_node(
        "qdrant",
        nodes.ask.adaptive.subgraphs.retrieval.qdrant.node.retrieve,
    )
    workflow.add_node(
        "neo4j",
        nodes.ask.adaptive.subgraphs.retrieval.neo4j.node.retrieve,
    )
    workflow.add_node(
        "web_search",
        nodes.ask.adaptive.subgraphs.retrieval.web_search.node.retrieve,
    )
    workflow.add_node(
        "fuse_evidence",
        nodes.ask.adaptive.subgraphs.retrieval.fuse.node.fuse_evidence,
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
    # Retrieval keeps LangChain Document objects internally; the parent graph
    # checkpoints their JSON-safe projection after this subgraph returns.
    return workflow.compile(checkpointer=False)
