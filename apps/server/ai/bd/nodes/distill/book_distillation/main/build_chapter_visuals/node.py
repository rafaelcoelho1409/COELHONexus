"""Fan out visual generation after the chapter guides have been saved."""
from __future__ import annotations
import domains
from . import service
from ...... import graphs

from langgraph.runtime import Runtime


async def build_chapter_visuals(
    graph_state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    if graph_state.get("replay_target_node") in domains.bd.distill.ai.params.REPORT_STAGE_NODES:
        return {}

    dependencies = runtime.context

    async def execute() -> dict:
        completed = []
        logical_chapters = graph_state.get("logical_chapter_batch")
        if logical_chapters is None:
            logical_chapters = [
                {
                    "chapter_id": ref.get("structure_id", ref["chapter_id"]),
                    "retrieval_id": ref.get("structure_id", ref["chapter_id"]),
                    "structure_id": ref.get("structure_id", ref["chapter_id"]),
                    "title": ref.get("title", "Chapter"),
                    "section_path": ref["section_path"],
                    "first_page": ref["first_page"],
                    "last_page": ref["last_page"],
                    "unit_ids": ref["unit_ids"],
                    "chapter_refs": [ref],
                }
                for ref in graph_state.get("chapter_batch", [])
            ]
        total_count = graph_state.get("total_logical_chapters")
        if type(total_count) is not int or total_count < len(logical_chapters):
            total_count = len(logical_chapters)
        for logical_chapter in logical_chapters:
            chapter_id = logical_chapter["chapter_id"]
            await graphs.service.report_node_item_progress(
                dependencies.progress_callback,
                "build_chapter_visuals",
                chapter_id,
                "running",
                total_count = total_count,
            )
            output = await service.build_chapter_visuals(
                dependencies,
                {**graph_state, "logical_chapter": logical_chapter},
            )
            completed.extend(output.get("completed_chapters", []))
            await graphs.service.report_node_item_progress(
                dependencies.progress_callback,
                "build_chapter_visuals",
                chapter_id,
                "done",
                total_count = total_count,
            )
            await graphs.service.report(
                dependencies.progress_callback,
                kind = "chapter_visuals",
                status = "done",
                chapter_id = chapter_id,
            )
            await graphs.service.report(
                dependencies.progress_callback,
                kind = "chapter",
                status = "done",
                chapter_id = chapter_id,
            )
        return {"completed_chapters": completed}

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "build_chapter_visuals",
        execute,
        controls = dependencies.controls,
    )
