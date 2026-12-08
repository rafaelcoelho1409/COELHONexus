"""YCS Ask's Elasticsearch source node."""

from __future__ import annotations
import domains
from ....... import graphs

from langgraph.runtime import Runtime


async def retrieve(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    async def execute() -> dict:
        if state.get("route") == "external_search":
            return {
                "elasticsearch_results": {"status": "skipped", "documents_by_query": {}}
            }
        queries = state.get("queries") or [state.get("question", "")]
        query = str(state.get("search_query") or queries[0] or "")
        extra = [str(item) for item in queries[1:]]
        result = await domains.ycs.ask.ai.retriever.service.retrieve_source_detailed_by_query(
            runtime.context.retrievers,
            "elasticsearch",
            query,
            state.get("channel_ids") or None,
            extra,
            frozenset(state.get("skipped_arms") or []),
            scope_query=str(state.get("question") or query),
        )
        return {"elasticsearch_results": result}

    return await graphs.ask.adaptive.progress.run_node("elasticsearch", execute)
