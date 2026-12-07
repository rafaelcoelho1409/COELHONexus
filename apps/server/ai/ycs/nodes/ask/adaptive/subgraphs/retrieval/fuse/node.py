"""Fuse transcript source rankings while keeping web evidence separately cited."""
from __future__ import annotations
import domains
from ....... import graphs

from langgraph.config import get_stream_writer
from langgraph.runtime import Runtime


async def fuse_evidence(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    async def execute() -> dict:
        update = domains.ycs.ask.rag.standard.nodes.retrieve.node.fuse_sources(
            state,
            runtime.context.retriever,
        )
        sub_results = update.get("sub_results") or []
        if sub_results:
            try:
                writer = get_stream_writer()
            except RuntimeError:
                writer = None
            if writer is not None:
                for result in sub_results:
                    if isinstance(result, dict):
                        writer({"sub_result": result})
        return update

    return await graphs.ask.adaptive.progress.run_node("fuse_evidence", execute)
