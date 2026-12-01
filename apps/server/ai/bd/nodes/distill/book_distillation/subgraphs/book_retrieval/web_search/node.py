"""Web-search retrieval node for the Distill pipeline."""
from __future__ import annotations
from . import service
from ....... import graphs

from langgraph.runtime import Runtime


async def web_search_retrieval(
    state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    dependencies = runtime.context
    return await graphs.service.run_node(
        dependencies.progress_callback,
        "web_search",
        lambda: service.retrieve(state, dependencies),
        controls = dependencies.controls,
    )
