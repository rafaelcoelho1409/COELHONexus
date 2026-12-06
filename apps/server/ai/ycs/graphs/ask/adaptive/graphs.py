"""YCS Ask graph factory kept at the API's established import path."""
from __future__ import annotations

from typing import Any

from . import service


def adaptive_rag_graph(
    retriever: Any,
    grader: Any,
    llm: Any,
    checkpointer: Any | None = None,
    neo4j_graph: Any | None = None,
    llm_fast: Any | None = None,
):
    """Build YCS Ask with an independent, transcript-aware node graph."""
    return service.adaptive_ask_graph(
        retriever=retriever,
        grader=grader,
        model=llm,
        checkpointer=checkpointer,
        neo4j_graph=neo4j_graph,
        fast_model=llm_fast,
    )
