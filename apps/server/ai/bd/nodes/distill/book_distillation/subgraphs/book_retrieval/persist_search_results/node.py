"""Persist external search leads as a thin LangGraph node."""

from __future__ import annotations
from . import service
from ....... import graphs

from langgraph.runtime import Runtime


async def persist_search_results(
    state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime,
) -> dict:
    dependencies = runtime.context

    async def operation() -> dict:
        progress_callback = getattr(dependencies, "progress_callback", None)
        if progress_callback is not None:
            await graphs.service.report_node_work_plan(
                progress_callback, "persist_search_results", 1
            )
            await graphs.service.report_node_item_progress(
                progress_callback,
                "persist_search_results",
                "persist_search_results",
                "running",
                total_count=1,
            )
        result = await service.persist_search_results(state, dependencies)
        if progress_callback is not None:
            await graphs.service.report_node_item_progress(
                progress_callback,
                "persist_search_results",
                "persist_search_results",
                "done",
                total_count=1,
            )
        return result

    if hasattr(dependencies, "progress_callback") and hasattr(dependencies, "controls"):
        return await graphs.service.run_node(
            dependencies.progress_callback,
            "persist_search_results",
            operation,
            controls=dependencies.controls,
        )
    return await operation()
