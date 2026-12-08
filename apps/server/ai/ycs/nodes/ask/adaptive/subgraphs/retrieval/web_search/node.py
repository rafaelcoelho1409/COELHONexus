"""Optional external-search source node for YCS Ask."""

from __future__ import annotations
from .... import main
from ....... import graphs


def _status(raw_status: str) -> str:
    normalized = raw_status.casefold().strip()
    if normalized in {"ok", "complete", "completed", "success", "available"}:
        return "ok"
    if normalized in {"empty", "no_results", "no_results_found"}:
        return "empty"
    if normalized in {"not_requested", "skipped"}:
        return "skipped"
    return "failed"


async def retrieve(state: dict) -> dict:
    async def execute() -> dict:
        if state.get("route") != "external_search" and not state.get(
            "use_external_search"
        ):
            return {
                "external_search_status": "not_requested",
                "web_search_result": {"status": "skipped", "source": "web_search"},
            }

        result = await main.web_search.node.search_external(state)
        raw_status = str(result.get("external_search_status") or "unavailable")
        return {
            **result,
            "web_search_result": {
                "status": _status(raw_status),
                "source": "web_search",
                "query": str(
                    state.get("external_search_query") or state.get("question") or ""
                ),
                "citation_count": len(result.get("external_search_citations") or []),
            },
        }

    return await graphs.ask.adaptive.progress.run_node("web_search", execute)
