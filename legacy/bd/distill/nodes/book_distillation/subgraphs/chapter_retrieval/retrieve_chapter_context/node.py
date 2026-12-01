"""Retrieve chapter-scoped evidence before writing its chapter guides."""
from __future__ import annotations
from . import service
from ........ import graphs

from langgraph.runtime import Runtime


async def retrieve_chapter_context(
    graph_state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    dependencies = runtime.context
    retrieval_ref = graph_state["chapter_retrieval_ref"]
    retrieval_id = retrieval_ref["retrieval_id"]

    async def execute() -> dict:
        await graphs.service.report_node_activity(
            dependencies.progress_callback,
            "retrieve_chapter_context",
            f"Retrieving {retrieval_ref['title']} · pages "
            f"{retrieval_ref['first_page']}–{retrieval_ref['last_page']}",
        )
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            "retrieve_chapter_context",
            retrieval_id,
            "running",
            total_count = graph_state.get("total_chapter_retrievals"),
        )
        result = await service.retrieve_chapter_context(
            dependencies.storage,
            graph_state,
            dependencies,
        )
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            "retrieve_chapter_context",
            retrieval_id,
            "done",
            total_count = graph_state.get("total_chapter_retrievals"),
        )
        return {"chapter_retrieval_results": [result]}

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "retrieve_chapter_context",
        execute,
        controls = dependencies.controls,
    )
