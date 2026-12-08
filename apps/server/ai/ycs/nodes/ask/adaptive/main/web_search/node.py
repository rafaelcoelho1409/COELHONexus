"""Fetch external evidence for a planned YCS Ask web-search route."""
from __future__ import annotations
from ...... import tools


async def search_external(state: dict) -> dict:
    question = str(
        state.get("external_search_query")
        or state.get("search_query")
        or state.get("question")
        or ""
    )
    result = await tools.web_search.service.search_web_detailed(
        question,
        session_id=state.get("thread_id"),
    )
    return {
        "external_search_status": result["status"],
        "external_search_context": result["context"],
        "external_search_citations": result["citations"],
    }
