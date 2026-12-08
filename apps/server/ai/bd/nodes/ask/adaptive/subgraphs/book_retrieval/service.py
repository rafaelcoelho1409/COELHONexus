"""Ask-specific orchestration for bounded source retrieval tools."""

from __future__ import annotations
import domains
from . import params
from ...... import tools

import asyncio
import logging
import time
from typing import Any, Literal


logger = logging.getLogger(__name__)
RetrievalSource = Literal["elasticsearch", "qdrant", "neo4j"]


def normalize_queries(values: Any) -> list[str]:
    """Normalize, deduplicate, and bound the planner's book retrieval queries."""
    if not isinstance(values, list):
        return []
    queries = [
        " ".join(str(value).split())[: params.MAX_QUERY_CHARS]
        for value in values
        if str(value).strip()
    ]
    return list(dict.fromkeys(query for query in queries if query))[
        : params.MAX_QUERIES
    ]


async def execute_source(
    source: RetrievalSource,
    state: dict[str, Any],
    context: Any,
) -> list[dict[str, Any]]:
    """Run each planned query once through its source-specific FastMCP tool."""
    queries = normalize_queries(state.get("retrieval_queries") or state.get("queries"))

    async def retrieve_one(query: str) -> dict[str, Any]:
        started = time.monotonic()
        session = tools.retrieval.entities.RetrievalSession(
            book_id=context.book_id,
            run_id=context.run_id,
            source=source,
        )
        try:
            neo4j_intent = None
            if source == "neo4j":
                neo4j_intent = domains.bd.ingestion.source.retrieval.schemas.Neo4jQueryIntent.model_validate(
                    state.get("neo4j_intent") or {}
                )
            await asyncio.wait_for(
                tools.retrieval.service.call_source_tool(
                    session,
                    query,
                    source=source,
                    neo4j_intent=neo4j_intent,
                ),
                timeout=params.SOURCE_TIMEOUT_S,
            )
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            logger.warning("BD Ask retrieval timed out source=%s", source)
            return {
                "query": query,
                "status": "timeout",
                "evidence": [],
                "error_type": "TimeoutError",
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
        except Exception as error:  # noqa: BLE001 — sibling sources and queries remain useful.
            logger.warning(
                "BD Ask FastMCP retrieval failed source=%s error_type=%s",
                source,
                type(error).__name__,
            )
            return {
                "query": query,
                "status": "unavailable",
                "evidence": [],
                "error_type": type(error).__name__,
                "duration_ms": int((time.monotonic() - started) * 1000),
            }

        evidence = (
            domains.bd.ingestion.ai.retrieval_index.retrieval.service.fuse_evidence(
                session.ranked_lists
            )
        )
        status = (
            "complete"
            if evidence
            else (session.statuses[-1] if session.statuses else "no_results")
        )
        return {
            "query": query,
            "status": status,
            "evidence": evidence,
            "error_type": session.error_type or "",
            "duration_ms": int((time.monotonic() - started) * 1000),
        }

    return await asyncio.gather(*(retrieve_one(query) for query in queries))
