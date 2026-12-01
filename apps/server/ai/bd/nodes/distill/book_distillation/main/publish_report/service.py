"""Invoke the editorial-review model during Learning Guide publication."""
from __future__ import annotations
import domains
from ...... import agents, graphs


async def publish_report(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict,
) -> dict:
    """Provide the domain publisher with its optional typed editorial-review callback."""
    unit_refs = domains.bd.distill.ai.entities.merge_unique_unit_refs(
        [], state.get("completed_units", []),
    )
    await graphs.service.report_node_work_plan(
        dependencies.progress_callback,
        "publish_report",
        len(unit_refs),
    )

    async def review_report(packet: dict):
        return await agents.distill.report_reviewer.service.review_packet(
            dependencies.report_reviewer,
            packet,
            run_id = state["run_id"],
            context_kind = "publication",
        )

    async def report_unit_progress(unit_id: str, status: str, total_count: int) -> None:
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            "publish_report",
            unit_id,
            status,
            total_count = total_count,
        )

    return await domains.bd.distill.ai.publish_report.service.publish_report(
        dependencies.storage,
        {**state, "research_enabled": dependencies.research_enabled},
        review_report = review_report,
        on_unit_progress = report_unit_progress,
    )
