"""Fetch external evidence for a planned YCS Ask web-search route."""
from __future__ import annotations

import domains


async def search_external(state: dict) -> dict:
    question = str(
        state.get("external_search_query")
        or state.get("search_query")
        or state.get("question")
        or ""
    )
    result = await domains.ycs.ask.rag.service.search_web_detailed(
        question,
        session_id=state.get("thread_id"),
    )
    return {
        "external_search_status": result["status"],
        "external_search_context": result["context"],
        "external_search_citations": result["citations"],
    }
