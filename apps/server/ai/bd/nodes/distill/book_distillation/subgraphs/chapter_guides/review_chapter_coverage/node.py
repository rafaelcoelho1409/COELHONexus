"""Thin LangGraph shell for selective chapter-level coverage review."""

from __future__ import annotations
import domains
from . import service
from ....... import graphs

import asyncio

from langgraph.runtime import Runtime


async def review_chapter_coverage(
    graph_state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    dependencies = runtime.context

    async def execute() -> dict:
        chapters = graph_state.get("logical_chapters", [])
        total_count = len(chapters)
        if total_count == 0:
            raise ValueError("chapter merge produced no logical chapters to review")
        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            "review_chapter_coverage",
            total_count,
        )
        semaphore = asyncio.Semaphore(
            domains.bd.distill.ai.params.COVERAGE_REVIEW_CONCURRENCY
        )

        async def review_one(chapter: domains.bd.distill.ai.entities.LogicalChapterRef):
            async with semaphore:
                await graphs.service.report_node_item_progress(
                    dependencies.progress_callback,
                    "review_chapter_coverage",
                    chapter["chapter_id"],
                    "running",
                    total_count=total_count,
                )
                result = await service.review_chapter_coverage(
                    dependencies,
                    {**graph_state, "logical_chapters": [chapter]},
                )
                await graphs.service.report_node_item_progress(
                    dependencies.progress_callback,
                    "review_chapter_coverage",
                    chapter["chapter_id"],
                    "done",
                    total_count=total_count,
                )
                return result["reviewed_chapters"][0]

        reviewed = await asyncio.gather(*(review_one(chapter) for chapter in chapters))
        return {"reviewed_chapters": reviewed}

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "review_chapter_coverage",
        execute,
        controls=dependencies.controls,
    )
