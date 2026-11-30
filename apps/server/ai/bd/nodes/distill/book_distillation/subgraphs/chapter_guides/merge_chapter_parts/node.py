"""Thin LangGraph shell for deterministic chapter-part merging and completeness checks."""
from __future__ import annotations
from . import service
from ....... import graphs

from langgraph.runtime import Runtime


async def merge_chapter_parts(
    graph_state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    dependencies = runtime.context

    async def execute() -> dict:
        logical_chapters = graph_state.get("chapter_retrieval_refs", [])
        total_count = len(logical_chapters)
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "merge_chapter_parts",
            total_count,
        )
        result = await service.merge_chapter_parts(dependencies, graph_state)
        for chapter in result["logical_chapters"]:
            await graphs.service.report_node_item_progress(
                dependencies.progress_callback,
                "merge_chapter_parts",
                chapter["chapter_id"],
                "done",
                total_count = total_count,
            )
            await graphs.service.report(
                dependencies.progress_callback,
                kind = "chapter_guide",
                status = "done",
                chapter_id = chapter["chapter_id"],
            )
        return result

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "merge_chapter_parts",
        execute,
        controls = dependencies.controls,
    )
