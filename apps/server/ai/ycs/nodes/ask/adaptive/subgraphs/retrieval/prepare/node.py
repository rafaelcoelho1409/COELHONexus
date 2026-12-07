"""Prepare bounded YCS query variants before source fan-out."""
from __future__ import annotations
import domains
from ....... import graphs
from . import params


def _normalize_queries(values: object) -> list[str]:
    """Normalize, deduplicate, and bound planned transcript queries."""
    if not isinstance(values, list):
        return []

    max_query_chars = domains.ycs.ask.ai.retriever.params.MAX_QUERY_CHARS
    queries: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value is None:
            continue
        query = " ".join(str(value).split())[:max_query_chars]
        if query and query not in seen:
            queries.append(query)
            seen.add(query)
            if len(queries) >= params.MAX_QUERIES:
                break
    return queries


async def prepare_retrieval(state: dict) -> dict:
    async def execute() -> dict:
        rewritten_queries = _normalize_queries(state.get("retrieval_queries"))
        planned_queries = rewritten_queries or _normalize_queries(state.get("queries"))
        if not planned_queries:
            planned_queries = _normalize_queries([state.get("question")])
        if not planned_queries:
            return {
                "queries": [],
                "retrieval_queries": [],
                "search_query": "",
                "sub_results": [],
            }

        requested_primary = _normalize_queries([state.get("search_query")])
        primary_query = (
            planned_queries[0]
            if rewritten_queries or not requested_primary
            else requested_primary[0]
        )
        if primary_query not in planned_queries:
            planned_queries = _normalize_queries([primary_query, *planned_queries])
        return {
            "queries": planned_queries,
            "retrieval_queries": planned_queries,
            "search_query": primary_query,
            "sub_results": [],
        }

    return await graphs.ask.adaptive.progress.run_node(
        "prepare_retrieval", execute
    )
