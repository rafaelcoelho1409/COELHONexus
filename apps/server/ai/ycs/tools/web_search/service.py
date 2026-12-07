"""Call the keyless Parallel MCP endpoint for YCS Ask web evidence."""
from __future__ import annotations
import domains

import asyncio
import logging
from typing import Any

from . import domain, params


logger = logging.getLogger(__name__)
_client: Any = None
_tool: Any = None
_client_loop: asyncio.AbstractEventLoop | None = None


async def _get_search_tool() -> Any | None:
    """Build and cache the MCP search tool for the current event loop."""
    global _client, _tool, _client_loop
    current_loop = asyncio.get_running_loop()
    if _tool is not None and _client_loop is current_loop:
        return _tool
    if _client is not None and _client_loop is not current_loop:
        logger.info(
            "[ycs:web_search] event loop changed; dropping stale "
            "Parallel MCP client and re-connecting"
        )
        _client = None
        _tool = None
        _client_loop = None
    try:
        connection = domains.settings.mcp.entities.MCPConnection(
            provider_id="parallel",
            endpoint=params.PARALLEL_MCP_URL,
            headers={},
        )
        _client = domains.settings.mcp.service.build_langchain_mcp_adapter(
            connection,
            timeout_s=params.SEARCH_TIMEOUT_S,
        )
        async with _client:
            tools = await asyncio.wait_for(
                _client.list_tools(), timeout=params.SEARCH_TIMEOUT_S
            )
        by_name = {tool.name: tool for tool in tools}
        if "web_search" not in by_name:
            raise RuntimeError(
                f"Parallel MCP server has no 'web_search' tool (got: {list(by_name)})"
            )
        _tool = by_name["web_search"]
        _client_loop = current_loop
        logger.info(
            f"[ycs:web_search] connected to Parallel MCP — tool {_tool.name!r} ready"
        )
    except Exception as error:  # noqa: BLE001 - web evidence is best effort.
        _client = None
        _tool = None
        _client_loop = None
        logger.warning(
            f"[ycs:web_search] Parallel MCP init failed — web fallback unavailable "
            f"this call: {type(error).__name__}: {error}"
        )
        return None
    return _tool


async def search_web_detailed(
    question: str,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Return normalized web context, source cards, and an explicit outcome."""
    if not question or not question.strip():
        return {"status": "empty", "context": "", "citations": []}
    try:
        tool = await _get_search_tool()
        if tool is None:
            return {"status": "failed", "context": "", "citations": []}
        args: dict[str, Any] = {
            "search_queries": [question],
            "objective": question,
        }
        if session_id:
            args["session_id"] = session_id[:100]
        raw = await asyncio.wait_for(
            tool.ainvoke(args), timeout=params.SEARCH_TIMEOUT_S
        )
        context = domain.format_web_search_results(raw)
        citations = domain.format_web_search_citations(raw)
        return {
            "status": "ok" if context and citations else "empty",
            "context": context,
            "citations": citations,
        }
    except Exception as error:  # noqa: BLE001 - web evidence is best effort.
        logger.warning(
            f"[ycs:web_search] search failed for {question[:80]!r}: "
            f"{type(error).__name__}: {error}"
        )
        return {"status": "failed", "context": "", "citations": []}


async def search_web(question: str, session_id: str | None = None) -> str:
    """Return only the formatted context for callers that do not need citations."""
    result = await search_web_detailed(question, session_id)
    return str(result.get("context") or "")
