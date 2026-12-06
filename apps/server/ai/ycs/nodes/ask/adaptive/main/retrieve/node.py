"""YCS transcript-retrieval node adapter."""
from __future__ import annotations

import domains


async def retrieve(state: dict, retriever) -> dict:
    retrieval_queries = state.get("retrieval_queries") or []
    retrieval_state = (
        {
            **state,
            "queries": retrieval_queries,
            "search_query": retrieval_queries[0],
        }
        if retrieval_queries
        else state
    )
    return await domains.ycs.ask.rag.standard.nodes.retrieve.node.retrieve(
        retrieval_state,
        retriever,
        state.get("channel_ids") or None,
    )
