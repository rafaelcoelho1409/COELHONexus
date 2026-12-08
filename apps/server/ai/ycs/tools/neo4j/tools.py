"""YCS-scoped Neo4j graph retrieval tool for the Ask specialist."""

from __future__ import annotations
from . import entities, params
import domains

import json
from typing import Annotated

from langchain.tools import ToolRuntime, tool
from pydantic import Field


@tool
async def retrieve_neo4j(
    query: Annotated[str, Field(min_length=1, max_length=4_000)],
    runtime: ToolRuntime[entities.RetrievalSession],
) -> str:
    """Search the YCS knowledge graph, honoring the active channel scope."""
    session = runtime.context
    clean_query = query.strip()
    scope_query = (session.scope_query or "").strip() or clean_query
    retrieval = (
        await domains.ycs.ask.ai.retriever.service.retrieve_source_detailed_by_query(
            session.retrievers,
            "neo4j",
            clean_query,
            session.channel_ids or None,
            scope_query=scope_query,
        )
    )
    documents_by_query = retrieval.get("documents_by_query") or {}
    results = []
    total_count = sum(len(documents or []) for documents in documents_by_query.values())
    for matched_query, documents in documents_by_query.items():
        for document in documents or []:
            metadata = document.metadata if isinstance(document.metadata, dict) else {}
            results.append(
                {
                    "matched_query": matched_query,
                    "video_id": metadata.get("video_id", ""),
                    "parent_video_id": metadata.get("parent_video_id", ""),
                    "transcript_id": metadata.get("transcript_id", ""),
                    "title": metadata.get("title", ""),
                    "channel": metadata.get("channel", ""),
                    "channel_id": metadata.get("channel_id", ""),
                    "lang": metadata.get("lang", ""),
                    "upload_date": metadata.get("upload_date", ""),
                    "url": metadata.get("webpage_url", ""),
                    "entity_id": metadata.get("entity_id", ""),
                    "entity_labels": metadata.get("entity_labels", []),
                    "relationship": metadata.get("relationship", ""),
                    "match_type": metadata.get("match_type", ""),
                    "source": metadata.get("source", "neo4j_graph"),
                    "text": str(document.page_content or "")[
                        : params.MAX_PASSAGE_CHARS
                    ],
                }
            )
            if len(results) >= params.MAX_RESULTS:
                break
        if len(results) >= params.MAX_RESULTS:
            break
    return json.dumps(
        {
            "source": "neo4j",
            "query": clean_query,
            "status": retrieval.get("status", "failed"),
            "count": len(results),
            "total_count": total_count,
            "results": results,
        },
        ensure_ascii=False,
        default=str,
    )
