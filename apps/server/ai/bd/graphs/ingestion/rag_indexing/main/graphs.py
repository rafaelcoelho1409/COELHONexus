"""Compile the post-publication retrieval-index graph for a processed book."""

from __future__ import annotations
import domains
from .. import entities, states
from ..... import nodes

from typing import Any

from langgraph.graph import END, START, StateGraph


def retrieval_index_graph(checkpointer: Any | None = None):
    """Compile the full-text, vector, and knowledge-graph indexing workflow."""
    workflow = StateGraph(
        states.ProcessedBookIndexState,
        context_schema=entities.ProcessedBookIndexDependencies,
    )

    def add_node(name, action):
        workflow.add_node(
            name,
            domains.settings.observability.service.trace_bd_node(
                "ingestion",
                "rag_indexing",
                name,
                action,
            ),
        )

    add_node(
        "pin_sources",
        nodes.ingestion.rag_indexing.main.pin_sources.node.pin_sources,
    )
    add_node(
        "elasticsearch",
        nodes.ingestion.rag_indexing.main.elasticsearch.node.index_pages,
    )
    add_node(
        "qdrant",
        nodes.ingestion.rag_indexing.main.qdrant.node.index_pages,
    )
    add_node(
        "neo4j",
        nodes.ingestion.rag_indexing.main.neo4j.node.index_book_graph,
    )
    add_node(
        "publish_retrieval_index",
        nodes.ingestion.rag_indexing.main.publish_retrieval_index.node.publish_retrieval_index,
    )
    workflow.add_edge(START, "pin_sources")
    workflow.add_edge("pin_sources", "elasticsearch")
    workflow.add_conditional_edges(
        "elasticsearch",
        domains.bd.ingestion.ai.retrieval_index.domain.dispatch_to_stores,
        ["qdrant", "neo4j"],
    )
    workflow.add_edge(["qdrant", "neo4j"], "publish_retrieval_index")
    workflow.add_conditional_edges(
        "qdrant",
        lambda state: (
            domains.bd.ingestion.ai.retrieval_index.domain.publish_after_replayed_store(
                state,
                "qdrant",
            )
        ),
        ["publish_retrieval_index"],
    )
    workflow.add_conditional_edges(
        "neo4j",
        lambda state: (
            domains.bd.ingestion.ai.retrieval_index.domain.publish_after_replayed_store(
                state,
                "neo4j",
            )
        ),
        ["publish_retrieval_index"],
    )
    workflow.add_edge("publish_retrieval_index", END)
    return workflow.compile(
        checkpointer=checkpointer, name="bd_ingestion_retrieval_index"
    )
