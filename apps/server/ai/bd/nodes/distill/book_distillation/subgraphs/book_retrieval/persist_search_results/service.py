"""Persist the bounded Search MCP result for later source verification."""

from __future__ import annotations
import domains
from typing import Any


async def persist_search_results(
    state: dict[str, Any], dependencies: Any
) -> dict[str, Any]:
    result = state.get("web_search_result") or {
        "status": "unavailable",
        "source": "web_search",
        "evidence": [],
        "queries": [],
    }
    persisted = {
        "evidence": result.get("evidence")
        if isinstance(result.get("evidence"), list)
        else [],
        "source_status": {"web_search": str(result.get("status") or "unavailable")},
        "source_queries": {
            "web_search": [str(value)[:1000] for value in result.get("queries", [])]
            if isinstance(result.get("queries"), list)
            else [],
        },
    }
    if hasattr(dependencies, "storage"):
        await domains.bd.distill.ai.retrieval_context.service.persist_retrieval_context(
            dependencies.storage,
            dependencies.book_id,
            dependencies.run_id,
            state,
            persisted,
        )
    return persisted
