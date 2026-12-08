"""Build deterministic chapter-search execution and replay inputs."""

from __future__ import annotations
import domains

from typing import Any


def prepare_retrieval(
    state: dict[str, Any],
    *,
    research_enabled: bool,
    source_names: tuple[str, ...],
    persisted_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Select chapter-search work and restore persisted inputs for replay."""
    output: dict[str, Any] = {"include_web": bool(research_enabled)}
    replay_target = state.get("replay_target_node")
    replay_targets = {*source_names, "persist_search_results"}
    if replay_target in replay_targets:
        if isinstance(persisted_context, dict):
            output.update(
                {
                    key: persisted_context[key]
                    for key in domains.bd.distill.ai.retrieval_context.domain.PERSISTED_FIELDS
                    if key in persisted_context
                }
            )
        output["retrieval_sources_to_run"] = (
            [replay_target] if replay_target in source_names else []
        )
    else:
        output["retrieval_sources_to_run"] = list(source_names)
    return output
