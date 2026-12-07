"""Deterministic graph-state rules for retrieval-index node replay."""
from __future__ import annotations
from .. import params

from typing import Any


def replay_state(
    state: dict[str, Any],
    node_id: str,
    *,
    store_statuses: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Preserve valid results, clearing this node and rerunning an incomplete store sibling."""
    if node_id not in params.REPLAY_DESCENDANTS:
        raise ValueError(f"unknown retrieval-index replay node {node_id!r}")
    updated = dict(state)
    if store_statuses is not None:
        updated["qdrant_status"] = store_statuses.get("qdrant", "pending")
        updated["neo4j_status"] = store_statuses.get("neo4j", "pending")
    for downstream_node in params.REPLAY_DESCENDANTS[node_id]:
        updated.update(params.NODE_OUTPUT_DEFAULTS[downstream_node])
    if node_id in {"qdrant", "neo4j"} and all(
        updated.get(f"{store}_status") != "done"
        for store in ("qdrant", "neo4j")
    ):
        # If both stores are incomplete, re-run them in the graph's normal fan-out.
        # That lets the sibling cancelled by the earlier failure recover in the same replay.
        updated["replay_from_node"] = None
    else:
        updated["replay_from_node"] = node_id
    return updated


def retained_llm_nodes(node_id: str) -> set[str]:
    """Return usage-node IDs that remain valid after replaying this graph node."""
    invalidated = {
        usage_node
        for graph_node in params.REPLAY_DESCENDANTS[node_id]
        for usage_node in params.LLM_COUNTER_NODES_BY_GRAPH_NODE[graph_node]
    }
    all_usage_nodes = {
        usage_node
        for nodes in params.LLM_COUNTER_NODES_BY_GRAPH_NODE.values()
        for usage_node in nodes
    }
    return all_usage_nodes - invalidated
