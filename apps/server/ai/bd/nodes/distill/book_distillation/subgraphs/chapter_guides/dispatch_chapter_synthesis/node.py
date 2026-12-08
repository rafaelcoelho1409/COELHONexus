"""Join chapter retrieval results and fan them out to bounded synthesis tasks."""

from __future__ import annotations
import domains
from ....... import graphs

from langgraph.runtime import Runtime
from langgraph.types import Send


def _synthesis_sends(
    state: graphs.distill.book_distillation.states.DistillRunState,
) -> list[Send]:
    chapter_groups = state.get("chapter_group_refs", [])
    if not chapter_groups:
        raise ValueError("chapter preparation did not produce any synthesis groups")
    identity = domains.bd.distill.ai.domain.graph_identity(state)
    sends = []
    seen_group_ids = set()
    for chapter_group in chapter_groups:
        group_id = chapter_group.get("structure_id")
        if not isinstance(group_id, str) or not group_id or group_id in seen_group_ids:
            raise ValueError(
                "prepared chapter groups contain a missing or duplicate identity"
            )
        seen_group_ids.add(group_id)
        chapter_refs = chapter_group.get("chapter_refs", [])
        if not chapter_refs:
            raise ValueError(f"chapter group {group_id!r} has no prepared guide parts")
        for ref in chapter_refs:
            sends.append(
                Send(
                    "synthesize_chapter",
                    {
                        **identity,
                        "chapter_batch": [ref],
                    },
                )
            )
    if not sends:
        raise ValueError("chapter preparation did not produce any guide inputs")
    return sends


async def dispatch_chapter_synthesis(
    graph_state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    """Validate the prepared chapter fan-out at a checkpointed graph barrier."""
    dependencies = runtime.context

    async def execute() -> dict:
        _synthesis_sends(graph_state)
        return {}

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "dispatch_chapter_synthesis",
        execute,
        controls=dependencies.controls,
    )


def route_chapter_synthesis(
    state: graphs.distill.book_distillation.states.DistillRunState,
) -> list[Send]:
    """Fan out one synthesis task per prepared guide part after the retrieval join."""
    return _synthesis_sends(state)
