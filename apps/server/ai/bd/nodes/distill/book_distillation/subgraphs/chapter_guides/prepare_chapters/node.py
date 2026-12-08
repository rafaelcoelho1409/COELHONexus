"""Prepare chapter inputs and route chapter synthesis batches."""

from __future__ import annotations
import domains
from ....... import graphs

from langgraph.runtime import Runtime


async def prepare_chapters(
    graph_state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    dependencies = runtime.context

    async def execute() -> dict:
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "prepare_chapters",
            len(graph_state.get("completed_units", [])),
        )

        async def report_unit_progress(
            unit_id: str, status: str, total_count: int
        ) -> None:
            await graphs.service.report_node_item_progress(
                dependencies.progress_callback,
                "prepare_chapters",
                unit_id,
                status,
                total_count=total_count,
            )

        result = await domains.bd.distill.ai.synthesize.service.prepare_chapters(
            dependencies.storage,
            graph_state,
            on_unit_progress=report_unit_progress,
        )
        await graphs.service.report(
            dependencies.progress_callback,
            kind="chapter_plan",
            total_chapters=len(result.get("chapter_group_refs", [])),
        )
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "synthesize_chapter",
            len(result.get("chapter_refs", [])),
        )
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "merge_chapter_parts",
            len(result.get("chapter_group_refs", [])),
        )
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "review_chapter_coverage",
            len(result.get("chapter_group_refs", [])),
        )
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "build_chapter_visuals",
            len(result.get("chapter_group_refs", [])),
        )
        return result

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "prepare_chapters",
        execute,
        controls=dependencies.controls,
    )
