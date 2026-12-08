"""Search MCP connection and run-scoped source-read orchestration."""

from __future__ import annotations
import domains
import entrypoints
from . import domain, entities, params
from .. import retrieval

import asyncio
import hashlib
import json
import time
from typing import Any, cast

from fastmcp import Client


async def _resolve_remote_reader(session: entities.SearchSession) -> Any | None:
    if session.reader_initialized:
        return session.remote_read_tool
    session.reader_initialized = True

    try:
        connection = (
            await domains.settings.search.service.resolve_default_mcp_connection_async()
        )
    except Exception as error:  # noqa: BLE001 — a settings outage should not fail the agent run.
        session.error_type = type(error).__name__
        return None
    if connection is None:
        session.error_type = "SearchConnectionUnavailable"
        return None
    if session.provider_id and session.provider_id != connection.provider_id:
        session.error_type = "SearchProviderChanged"
        return None

    session.provider_id = connection.provider_id
    try:
        client = domains.settings.mcp.service.build_langchain_mcp_adapter(
            connection,
            timeout_s=params.SEARCH_TIMEOUT_S,
        )
        async with client:
            tools = await asyncio.wait_for(
                client.list_tools(),
                timeout=params.SEARCH_TIMEOUT_S,
            )
    except asyncio.CancelledError:
        raise
    except Exception as error:  # noqa: BLE001 — Search MCP outages do not fail the agent run.
        session.error_type = type(error).__name__
        return None

    session.remote_connection = connection
    session.remote_read_tool = next(
        (
            item
            for item in tools
            if "search" not in item.name.casefold()
            and any(
                token in item.name.casefold()
                for token in ("fetch", "open", "read", "page", "content")
            )
            and domain.source_read_arguments(
                item,
                "https://source.invalid/",
                session.run_id,
                params.MAX_SOURCE_TEXT_CHARS,
            )
            is not None
        ),
        None,
    )
    if session.remote_read_tool is None:
        session.error_type = "SearchReadToolUnavailable"
    return session.remote_read_tool


async def search_mcp_web(
    session: entities.SearchSession,
    query: str,
    chapter_id: str | None = None,
) -> str:
    """Call BD's bounded Search MCP tool and retain normalized run-scoped sources."""
    normalized_query = " ".join(query.split())[:400].strip()
    if not normalized_query:
        session.status = "invalid_query"
        return json.dumps({"status": "invalid_query", "sources": []})

    async with session.lock:
        cached = session.query_results.get(normalized_query.casefold())
        if cached is not None:
            _attach_chapter(session, cached, chapter_id)
            return json.dumps(
                {
                    "status": session.status,
                    "provider_id": session.provider_id,
                    "query": normalized_query,
                    "sources": cached,
                }
            )
        if len(session.queries) >= session.max_queries:
            session.query_limit_reached = True
            return json.dumps(
                {
                    "status": "query_limit",
                    "effective_status": session.status,
                    "query_limit_reached": True,
                    "sources": list(session.sources.values()),
                }
            )

        session.queries.append(normalized_query)
        try:
            async with Client(
                entrypoints.mcp.server.mcp,
                timeout=params.MCP_SEARCH_TOOL_TIMEOUT_S,
            ) as client:
                result = await client.call_tool(
                    "bd_search_web", {"query": normalized_query}
                )
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 — one failed query should not fail the agent run.
            session.status = "unavailable" if not session.sources else "complete"
            session.error_type = type(error).__name__
            return json.dumps(
                {
                    "status": session.status,
                    "provider_id": session.provider_id,
                    "error_type": session.error_type,
                    "sources": [],
                }
            )

        data = retrieval.domain.to_plain_data(result.data)
        if (
            isinstance(data, dict)
            and set(data) == {"root"}
            and isinstance(data["root"], dict)
        ):
            data = data["root"]
        if not isinstance(data, dict):
            try:
                data = json.loads(str(data))
            except (TypeError, json.JSONDecodeError):
                data = {"status": "unavailable", "evidence": []}

        result_status = str(data.get("status") or "unavailable")
        if result_status not in {
            "disabled",
            "invalid_query",
            "no_results",
            "complete",
            "query_limit",
            "unavailable",
            "unsupported_provider",
        }:
            result_status = "unavailable"
        if result_status == "query_limit":
            session.query_limit_reached = True
        error_type = data.get("error_type")
        if isinstance(error_type, str):
            session.error_type = error_type[:100]
        remaining = session.max_sources - len(session.sources)
        source_records = (
            domain.sources_from_retrieval_evidence(
                data.get("evidence"),
                query=normalized_query,
                limit=max(remaining, 0),
            )
            if remaining > 0
            else []
        )
        for source in source_records:
            if chapter_id:
                source["chapter_ids"] = [chapter_id]
            prior = session.sources.get(source["source_id"])
            if prior is None:
                session.sources[source["source_id"]] = source
            elif chapter_id:
                prior["chapter_ids"] = list(
                    dict.fromkeys(
                        [
                            *prior.get("chapter_ids", []),
                            chapter_id,
                        ]
                    )
                )
        if source_records:
            session.provider_id = source_records[0]["provider_id"]
        session.status = cast(
            entities.SearchStatus,
            "complete"
            if session.sources
            else ("no_results" if result_status == "complete" else result_status),
        )
        session.query_results[normalized_query.casefold()] = source_records
        return json.dumps(
            {
                "status": session.status,
                "provider_id": session.provider_id,
                "query": normalized_query,
                "sources": source_records,
            },
            ensure_ascii=False,
        )


def _attach_chapter(
    session: entities.SearchSession,
    sources: list[dict[str, Any]],
    chapter_id: str | None,
) -> None:
    if not chapter_id:
        return
    for source in sources:
        source["chapter_ids"] = list(
            dict.fromkeys(
                [
                    *source.get("chapter_ids", []),
                    chapter_id,
                ]
            )
        )
        source_id = source.get("source_id")
        if isinstance(source_id, str) and source_id in session.sources:
            session.sources[source_id]["chapter_ids"] = source["chapter_ids"]


def restore_search_session(
    session: entities.SearchSession,
    result: Any,
) -> None:
    """Restore source IDs from checkpointed evidence without repeating web searches."""
    if session.queries or session.sources or not isinstance(result, dict):
        return

    queries = result.get("queries")
    if isinstance(queries, list):
        session.queries.extend(
            query.strip()[:400]
            for query in queries
            if isinstance(query, str) and query.strip()
        )
    status = result.get("status")
    allowed_statuses = {
        "disabled",
        "invalid_query",
        "no_results",
        "complete",
        "query_limit",
        "unavailable",
        "unsupported_provider",
    }
    session.status = cast(
        entities.SearchStatus,
        status
        if isinstance(status, str) and status in allowed_statuses
        else "unavailable",
    )
    chapter_queries = result.get("chapter_queries")
    session.query_limit_reached = isinstance(chapter_queries, list) and any(
        isinstance(item, dict) and item.get("query_limit_reached") is True
        for item in chapter_queries
    )
    error_type = result.get("error_type")
    if isinstance(error_type, str):
        session.error_type = error_type[:100]

    query = session.queries[0] if session.queries else "restored search result"
    source_records = domain.sources_from_retrieval_evidence(
        result.get("evidence"),
        query=query,
        limit=session.max_sources,
    )
    for source in source_records:
        session.sources.setdefault(source["source_id"], source)
    if source_records:
        session.provider_id = source_records[0]["provider_id"]


async def read_search_source(session: entities.SearchSession, source_id: str) -> str:
    """Read a previously returned source by its run-scoped ID and record its verified content hash."""
    normalized_id = source_id.strip()
    async with session.lock:
        source = session.sources.get(normalized_id)
        if source is None:
            return json.dumps({"status": "unknown_source", "source_id": normalized_id})
        cached_text = session.source_texts.get(normalized_id)
        if cached_text is not None:
            return json.dumps(
                {
                    "status": "complete",
                    "source_id": normalized_id,
                    "full_text_sha256": source.get("full_text_sha256"),
                    "text": cached_text,
                },
                ensure_ascii=False,
            )
        if len(session.read_source_ids) >= params.MAX_SOURCE_READS:
            return json.dumps({"status": "read_limit", "source_id": normalized_id})
        read_tool = await _resolve_remote_reader(session)
        if read_tool is None:
            return json.dumps(
                {
                    "status": "full_source_read_unsupported",
                    "source_id": normalized_id,
                    "error_type": session.error_type,
                }
            )
        arguments = domain.source_read_arguments(
            read_tool,
            str(source.get("url", "")),
            session.run_id,
            params.MAX_SOURCE_TEXT_CHARS,
        )
        if arguments is None:
            return json.dumps(
                {"status": "full_source_read_unsupported", "source_id": normalized_id}
            )
        session.read_source_ids.add(normalized_id)
        try:
            connection = session.remote_connection
            if connection is None:
                return json.dumps(
                    {
                        "status": "full_source_read_unsupported",
                        "source_id": normalized_id,
                        "error_type": "SearchConnectionUnavailable",
                    }
                )
            async with domains.settings.mcp.service.build_client(
                connection,
                timeout_s=params.SEARCH_TIMEOUT_S,
            ) as client:
                result = await asyncio.wait_for(
                    client.call_tool(read_tool.name, arguments),
                    timeout=params.SEARCH_TIMEOUT_S,
                )
            raw = result.data
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 — source-read failures do not fail the guide.
            return json.dumps(
                {
                    "status": "unavailable",
                    "source_id": normalized_id,
                    "error_type": type(error).__name__,
                }
            )
        text = domain.normalize_source_text(raw, params.MAX_SOURCE_TEXT_CHARS)
        if len(text) < 120:
            return json.dumps(
                {
                    "status": "unavailable",
                    "source_id": normalized_id,
                    "error_type": "InsufficientSourceText",
                }
            )
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        accessed_at = time.time()
        source.update(
            {
                "full_text_sha256": digest,
                "full_text_char_count": len(text),
                "full_text_accessed_at": accessed_at,
            }
        )
        session.source_texts[normalized_id] = text
        return json.dumps(
            {
                "status": "complete",
                "source_id": normalized_id,
                "title": source.get("title"),
                "url": source.get("url"),
                "full_text_sha256": digest,
                "text": text,
            },
            ensure_ascii=False,
        )
