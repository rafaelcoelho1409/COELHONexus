"""Prepare Distill retrieval state as a thin LangGraph node."""
from __future__ import annotations
from . import service
from ....... import graphs

from langgraph.runtime import Runtime


async def prepare_retrieval(
    state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    dependencies = runtime.context

    async def execute() -> dict:
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "prepare_retrieval",
            1,
        )
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            "prepare_retrieval",
            "chapter-search-plan",
            "running",
            total_count = 1,
        )
        result = await service.prepare_retrieval(state, dependencies)
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            "prepare_retrieval",
            "chapter-search-plan",
            "done",
            total_count = 1,
        )
        return result

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "prepare_retrieval",
        execute,
        controls=dependencies.controls,
    )
