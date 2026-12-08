"""Deterministic routing rules for the retrieval-index graph."""

from __future__ import annotations

from typing import Any


def dispatch_to_stores(state: dict[str, Any]) -> list[str]:
    """Run the normal parallel stores, or only the selected store when replaying a branch."""
    replay_from_node = state.get("replay_from_node")
    if replay_from_node in {"qdrant", "neo4j"}:
        return [replay_from_node]
    return ["qdrant", "neo4j"]


def publish_after_replayed_store(state: dict[str, Any], node_id: str) -> list[str]:
    """Publish a replay only after both independent store indexes are complete."""
    if (
        state.get("replay_from_node") == node_id
        and state.get("qdrant_status") == "done"
        and state.get("neo4j_status") == "done"
    ):
        return ["publish_retrieval_index"]
    return []
