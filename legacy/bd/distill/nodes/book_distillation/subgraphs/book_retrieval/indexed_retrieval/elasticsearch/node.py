"""Elasticsearch retrieval node for the Distill pipeline."""
from __future__ import annotations
from . import service
from ... import service as retrieval_service
from ........ import graphs

from langgraph.runtime import Runtime


async def elasticsearch_retrieval(
    state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    dependencies = runtime.context
    return await retrieval_service.run_source_node(
        "elasticsearch",
        state,
        dependencies,
        service.retrieve,
    )
