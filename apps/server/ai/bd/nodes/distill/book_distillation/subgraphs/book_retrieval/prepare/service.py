"""Load saved retrieval state and prepare chapter-search execution."""
from __future__ import annotations
import domains
from . import domain

from typing import Any


async def prepare_retrieval(
    state: dict[str, Any],
    dependencies: Any,
) -> dict[str, Any]:
    """Select chapter-search work and restore persisted replay data."""
    source_names = domains.bd.distill.ai.params.RETRIEVAL_SOURCE_NODES
    replay_target = state.get("replay_target_node")
    persisted_context = None
    if replay_target in {*source_names, "persist_search_results"}:
        persisted_context = await domains.bd.distill.ai.retrieval_context.service.read_persisted_retrieval_context(
            dependencies.storage,
            dependencies.book_id,
            dependencies.run_id,
        )
    return domain.prepare_retrieval(
        state,
        research_enabled = dependencies.research_enabled,
        source_names = source_names,
        persisted_context = persisted_context,
    )
