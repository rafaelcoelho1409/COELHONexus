"""Bounded external evidence retrieval through the user's selected Search MCP."""

from __future__ import annotations
import domains
from . import params
from ....... import graphs, tools

import asyncio
import time
from typing import Any

from langgraph.runtime import Runtime


def _tool_result_data(result: Any) -> Any:
    """Normalize FastMCP's result wrapper before extracting evidence."""
    data = getattr(result, "data", None)
    if data is None:
        data = getattr(result, "structured_content", None)
    if data is None:
        data = getattr(result, "structuredContent", None)
    if data is None:
        data = getattr(result, "content", result)
    return tools.retrieval.domain.to_plain_data(data)


def _tool_call_failed(result: Any) -> bool:
    """Handle both Python and wire-format names for MCP's error flag."""
    return bool(getattr(result, "is_error", False) or getattr(result, "isError", False))


async def search_external_evidence(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    """Search one explicit query and return source-owned, cited evidence records."""
    if not state.get("use_external_search"):
        return {"external_search_status": "not_requested"}

    prior_status = state.get("external_search_status")
    cached_external = list(state.get("external_documents") or [])
    if prior_status and prior_status != "not_requested":
        return {
            "external_search_status": prior_status,
            "external_search_provider": state.get("external_search_provider"),
            "external_search_query": state.get("external_search_query"),
            "external_search_error": state.get("external_search_error"),
            "external_documents": cached_external,
        }

    query = " ".join(
        str(state.get("external_search_query") or state.get("question") or "").split()
    )
    query = query[: params.MAX_QUERY_CHARS]
    if not query:
        return {"external_search_status": "invalid_query"}

    try:
        connection = (
            await domains.settings.search.service.resolve_default_mcp_connection_async()
        )
    except Exception as error:  # noqa: BLE001 — optional external search cannot break book retrieval.
        return {
            "external_search_status": "unavailable",
            "external_search_error": type(error).__name__,
        }
    if connection is None:
        return {
            "external_search_status": "unavailable",
            "external_search_error": "SearchConnectionUnavailable",
        }

    async def _read_source(
        source: dict,
        client: Any,
        read_tool: Any | None,
    ) -> tuple[str, bool]:
        if read_tool is None or not isinstance(getattr(read_tool, "name", None), str):
            return source["snippet"], False
        arguments = tools.web_search.domain.source_read_arguments(
            read_tool,
            source["url"],
            str(state.get("turn_id") or state.get("thread_id") or "bd-ask")[:100],
            params.MAX_SOURCE_CHARS,
        )
        if arguments is None:
            return source["snippet"], False
        try:
            result = await asyncio.wait_for(
                client.call_tool(read_tool.name, arguments),
                timeout=params.SEARCH_TIMEOUT_S,
            )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — a failed source read falls back to its search snippet.
            return source["snippet"], False
        if _tool_call_failed(result):
            return source["snippet"], False
        full_text = tools.web_search.domain.normalize_source_text(
            _tool_result_data(result),
            params.MAX_SOURCE_CHARS,
        )
        return (
            (full_text, True) if len(full_text) >= 120 else (source["snippet"], False)
        )

    try:
        client = domains.settings.mcp.service.build_client(
            connection,
            timeout_s=params.SEARCH_TIMEOUT_S,
        )
        async with client:
            available_tools = await asyncio.wait_for(
                client.list_tools(),
                timeout=params.SEARCH_TIMEOUT_S,
            )
            search_tools = [
                item
                for item in available_tools
                if isinstance(getattr(item, "name", None), str)
                and "search" in item.name.casefold()
            ]
            read_tool = next(
                (
                    item
                    for item in available_tools
                    if isinstance(getattr(item, "name", None), str)
                    and item not in search_tools
                    and any(
                        token in item.name.casefold()
                        for token in ("fetch", "open_url", "read_url", "fetch_page")
                    )
                ),
                None,
            )
            search_tool = next(
                (
                    item
                    for item in search_tools
                    if item.name.casefold().endswith("web_search")
                ),
                search_tools[0] if search_tools else None,
            )
            if search_tool is None:
                return {
                    "external_search_status": "unavailable",
                    "external_search_provider": connection.provider_id,
                    "external_search_error": "SearchToolUnavailable",
                }
            arguments = tools.web_search.domain.search_arguments(
                search_tool,
                query,
                str(state.get("turn_id") or state.get("thread_id") or "bd-ask")[:100],
            )
            if arguments is None:
                return {
                    "external_search_status": "unavailable",
                    "external_search_provider": connection.provider_id,
                    "external_search_error": "SearchToolSchemaUnsupported",
                }
            result = await asyncio.wait_for(
                client.call_tool(search_tool.name, arguments),
                timeout=params.SEARCH_TIMEOUT_S,
            )
            if _tool_call_failed(result):
                return {
                    "external_search_status": "unavailable",
                    "external_search_provider": connection.provider_id,
                    "external_search_error": "SearchToolCallFailed",
                }

            normalized = tools.web_search.domain.normalize_sources(
                _tool_result_data(result),
                provider_id=connection.provider_id,
                query=query,
                accessed_at=time.time(),
                limit=params.MAX_SOURCES,
            )
            source_records = normalized[: params.MAX_EVIDENCE_SOURCES]
            read_results = await asyncio.gather(
                *(_read_source(source, client, read_tool) for source in source_records)
            )
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 — internal evidence remains available if this server is down.
        return {
            "external_search_status": "unavailable",
            "external_search_provider": connection.provider_id,
            "external_search_error": type(error).__name__,
        }

    external_documents = []
    for source, (evidence_text, source_read) in zip(
        source_records, read_results, strict=True
    ):
        citation = {
            "title": source["title"],
            "url": source["url"],
            "book_id": runtime.context.book_id,
            "page": None,
            "chapter": source.get("publisher") or "",
            "section": "External search",
            "snippet": source["snippet"],
            "source": "external_search",
            "provider_id": source["provider_id"],
            "published_at": source.get("published_at"),
            "source_read": source_read,
        }
        external_documents.append(
            {
                "id": f"external:{source['source_id']}",
                "text": evidence_text,
                "score": 0.0,
                "source": "external_search",
                "citation": citation,
            }
        )

    return {
        "external_search_status": "complete" if external_documents else "no_results",
        "external_search_provider": connection.provider_id,
        "external_search_query": query,
        "external_documents": external_documents,
    }
