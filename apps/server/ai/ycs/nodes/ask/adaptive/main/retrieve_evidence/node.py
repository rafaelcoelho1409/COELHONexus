"""Invoke the parallel YCS retrieval graph and expose its root update."""

from __future__ import annotations
import domains
from ...... import graphs

from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.runtime import Runtime


async def retrieve_evidence(
    state: dict,
    config: RunnableConfig,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
    *,
    retrieval_workflow: Any,
) -> dict:
    """Run transcript retrieval and forward completed Deep facet results."""

    async def execute() -> dict:
        evidence_domain = domains.ycs.ask.ai.evidence.domain
        retrieval_state = dict(state)
        for key in ("documents", "pre_grade_documents"):
            if key in retrieval_state:
                retrieval_state[key] = evidence_domain.documents_from_state(
                    retrieval_state[key]
                )
        result = await retrieval_workflow.ainvoke(
            retrieval_state,
            config=config,
            context=runtime.context,
        )
        sub_results = result.get("sub_results") or []
        if sub_results:
            try:
                writer = get_stream_writer()
            except RuntimeError:
                writer = None
            if writer is not None:
                for item in sub_results:
                    if isinstance(item, dict):
                        writer({"sub_result": item})

        # Project the nested result so Deep facet outcomes stay visible in
        # root updates and the final SSE state.
        output_keys = (
            "documents",
            "pre_grade_documents",
            "retrieval_sources",
            "retrieval_statuses",
            "skipped_arms",
            "arm_empty_streaks",
            "queries",
            "retrieval_queries",
            "search_query",
            "sub_results",
            "elasticsearch_results",
            "qdrant_results",
            "neo4j_results",
            "web_search_result",
            "external_search_status",
            "external_search_query",
            "external_search_context",
            "external_search_citations",
        )
        output = {key: result[key] for key in output_keys if key in result}
        for key in ("documents", "pre_grade_documents"):
            if key in output:
                output[key] = evidence_domain.documents_to_state(output[key])
        return output

    return await graphs.ask.adaptive.progress.run_node("retrieve_evidence", execute)


def after_retrieval(state: dict) -> str:
    """Continue from retrieval to transcript evidence grading."""
    return "grade_documents"
