"""YCS-specific construction entry point for adaptive Ask."""
from __future__ import annotations

from typing import Any

from . import main


def adaptive_ask_graph(
    retriever: Any,
    grader: Any,
    model: Any,
    *,
    checkpointer: Any | None = None,
    neo4j_graph: Any | None = None,
    fast_model: Any | None = None,
):
    """Compile the copied YCS Ask orchestration against YCS retrieval services."""
    return main.graphs.adaptive_ask_graph(
        retriever=retriever,
        grader=grader,
        model=model,
        checkpointer=checkpointer,
        neo4j_graph=neo4j_graph,
        fast_model=fast_model,
    )
