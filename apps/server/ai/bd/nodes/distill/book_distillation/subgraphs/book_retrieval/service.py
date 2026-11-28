"""Execute bounded source specialists for the Distill book retrieval graph."""
from __future__ import annotations
import domains
from . import domain, params
from ...... import graphs, tools

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any


logger = logging.getLogger(__name__)


async def run_source_node(
    source: str,
    state: Any,
    dependencies: Any,
    retrieve: Callable[[Any, Any], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """Run one requested retrieval source and report its query attempt."""
    async def execute() -> dict[str, Any]:
        requested_sources = state.get("retrieval_sources_to_run")
        if isinstance(requested_sources, list) and source not in requested_sources:
            return {}

        await graphs.service.report_node_work_plan(
            dependencies.progress_callback,
            source,
            1,
        )
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            source,
            source,
            "running",
            total_count = 1,
        )
        if source == "web_search" and not state.get("include_web"):
            await graphs.service.report_node_activity(
                dependencies.progress_callback,
                source,
                "Web search was not requested for this run",
            )
        else:
            await graphs.service.report_node_activity(
                dependencies.progress_callback,
                source,
                f"Querying {source.replace('_', ' ')} through its MCP retrieval tool",
            )
        result = await retrieve(state, dependencies)
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            source,
            source,
            "done",
            total_count = 1,
        )
        return result

    return await graphs.service.run_node(
        dependencies.progress_callback,
        source,
        execute,
        controls = dependencies.controls,
    )


async def execute_retrieval_agent(
    source: str,
    agent_builder: Callable[..., Any],
    state: Any,
    context: Any,
) -> dict[str, Any]:
    """Run one source-limited Distill agent and return its validated tool results."""
    result_key = domains.bd.distill.ai.params.RETRIEVAL_RESULT_KEY_BY_SOURCE[source]
    if source == "web_search" and not state.get("include_web"):
        return {result_key: {"status": "not_requested", "source": source, "evidence": [], "queries": []}}

    if source == "web_search":
        session = tools.web_search.entities.SearchSession(run_id = context.run_id)
    else:
        session = tools.retrieval.entities.RetrievalSession(
            book_id = context.book_id,
            run_id = context.run_id,
            source = source,
        )

    query = str(state.get("query") or "")[:params.MAX_QUERY_CHARS]
    try:
        schema_context = await tools.retrieval.service.read_source_schema(source)
        agent = agent_builder(context.model, schema_context = schema_context)
        with domains.settings.llm_counter.service.llm_context(
            ns = "bd",
            run_id = context.counter_run_id or context.run_id,
            node_id = f"{context.counter_node_prefix}_{source}",
            stage = "retrieval",
        ):
            await asyncio.wait_for(
                agent.ainvoke(
                    {"messages": [{"role": "user", "content": query}]},
                    context = session,
                    config = {"callbacks": [domains.settings.llm_counter.service.LLMCounterCallback()]},
                ),
                timeout = params.AGENT_TIMEOUT_S,
            )
    except asyncio.CancelledError:
        raise
    except TimeoutError:
        logger.warning("BD Distill retrieval specialist timed out source=%s", source)
        return {result_key: {"status": "timeout", "source": source, "evidence": [], "queries": session.queries}}
    except Exception as error:  # noqa: BLE001 — sibling source results remain useful.
        logger.warning(
            "BD Distill retrieval specialist failed source=%s error_type=%s",
            source,
            type(error).__name__,
        )
        return {
            result_key: {
                "status": "unavailable",
                "source": source,
                "evidence": [],
                "queries": session.queries,
                "error_type": type(error).__name__,
            },
        }

    if source == "web_search":
        ranked_evidence = tools.web_search.domain.to_retrieval_evidence(
            list(session.sources.values())
        )
        evidence = domain.fuse_ranked_evidence([ranked_evidence] if ranked_evidence else [])
        status = "complete" if evidence else session.status
    else:
        evidence = domain.fuse_ranked_evidence(session.ranked_lists)
        status = "complete" if evidence else (
            session.statuses[-1] if session.statuses else "no_results"
        )

    return {
        result_key: {
            "status": status,
            "source": source,
            "evidence": evidence,
            "queries": session.queries,
            "error_type": session.error_type,
        },
    }
