"""Call the selected Search MCP service for YCS Ask web evidence."""

from __future__ import annotations
import domains
from . import domain, params

import asyncio
import hashlib
import logging
from typing import Any
from uuid import uuid4


logger = logging.getLogger(__name__)
_client: Any = None
_tool: Any = None
_client_loop: asyncio.AbstractEventLoop | None = None
_connection_fingerprint: str | None = None


def _fingerprint_connection(connection: Any) -> str:
    """Fingerprint connection settings without exposing credentials in logs."""
    headers = "\n".join(
        f"{name.casefold()}\0{value}"
        for name, value in sorted(connection.headers.items())
    )
    value = f"{connection.provider_id}\0{connection.endpoint}\0{headers}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _drop_cached_connection() -> None:
    global _client, _tool, _client_loop, _connection_fingerprint
    _client = None
    _tool = None
    _client_loop = None
    _connection_fingerprint = None


async def _get_search_tool() -> Any | None:
    """Build and cache a schema-compatible tool for the selected MCP service."""
    global _client, _tool, _client_loop, _connection_fingerprint
    current_loop = asyncio.get_running_loop()
    try:
        connection = (
            await domains.settings.search.service.resolve_default_mcp_connection_async()
        )
        if connection is None:
            _drop_cached_connection()
            logger.info(
                "[ycs:web_search] no tested default Search MCP service is available"
            )
            return None

        fingerprint = _fingerprint_connection(connection)
        if (
            _tool is not None
            and _client_loop is current_loop
            and _connection_fingerprint == fingerprint
        ):
            return _tool
        if _client is not None:
            logger.info(
                "[ycs:web_search] selected connection or event loop changed; "
                "reconnecting"
            )
            _drop_cached_connection()

        _client = domains.settings.mcp.service.build_langchain_mcp_adapter(
            connection,
            timeout_s=params.SEARCH_TIMEOUT_S,
        )
        async with _client:
            tools = await asyncio.wait_for(
                _client.list_tools(), timeout=params.SEARCH_TIMEOUT_S
            )
        search_tools = [
            tool
            for tool in tools
            if "search" in str(getattr(tool, "name", "")).casefold()
        ]
        search_tools.sort(
            key=lambda tool: (
                not str(getattr(tool, "name", "")).casefold().endswith("web_search"),
                str(getattr(tool, "name", "")).casefold(),
            )
        )
        _tool = next(
            (
                tool
                for tool in search_tools
                if domains.settings.search.domain.search_arguments(
                    tool, "search compatibility check", "settings-search-check"
                )
                is not None
            ),
            None,
        )
        if _tool is None:
            _drop_cached_connection()
            logger.warning(
                "[ycs:web_search] selected Search MCP service has no compatible "
                "search tool"
            )
            return None
        _client_loop = current_loop
        _connection_fingerprint = fingerprint
        logger.info(
            f"[ycs:web_search] connected to selected Search MCP service — "
            f"tool {_tool.name!r} ready"
        )
    except Exception as error:  # noqa: BLE001 - web evidence is best effort.
        _drop_cached_connection()
        logger.warning(
            "[ycs:web_search] Search MCP initialization failed — web fallback "
            f"unavailable this call: {type(error).__name__}"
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
        args = domains.settings.search.domain.search_arguments(
            tool,
            question,
            session_id or uuid4().hex,
        )
        if args is None:
            logger.warning(
                "[ycs:web_search] selected Search MCP tool no longer supports "
                "the advertised search schema"
            )
            return {"status": "failed", "context": "", "citations": []}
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
            f"[ycs:web_search] search failed: {type(error).__name__}"
        )
        return {"status": "failed", "context": "", "citations": []}


async def search_web(question: str, session_id: str | None = None) -> str:
    """Return only the formatted context for callers that do not need citations."""
    result = await search_web_detailed(question, session_id)
    return str(result.get("context") or "")
