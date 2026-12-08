"""YCS-scoped Elasticsearch retrieval tool for the Ask specialist."""

from __future__ import annotations
from . import entities, params
import domains

import json
from typing import Annotated

from langchain.tools import ToolRuntime, tool
from pydantic import Field


@tool
async def retrieve_elasticsearch(
    query: Annotated[str, Field(min_length=1, max_length=4_000)],
    runtime: ToolRuntime[entities.RetrievalSession],
) -> str:
    """Search YCS transcript passages in Elasticsearch, honoring the active channel scope."""
    session = runtime.context
    retrieval = (
        await domains.ycs.ask.ai.retriever.service.retrieve_source_detailed_by_query(
            session.retrievers,
            "elasticsearch",
            query.strip(),
            session.channel_ids or None,
            scope_query=query.strip(),
        )
    )
    documents = (retrieval.get("documents_by_query") or {}).get(query.strip(), [])
    results = []
    for document in documents[: params.MAX_RESULTS]:
        metadata = document.metadata if isinstance(document.metadata, dict) else {}
        results.append(
            {
                "video_id": metadata.get("video_id", ""),
                "parent_video_id": metadata.get("parent_video_id", ""),
                "transcript_id": metadata.get("transcript_id", ""),
                "title": metadata.get("title", ""),
                "channel": metadata.get("channel", ""),
                "channel_id": metadata.get("channel_id", ""),
                "lang": metadata.get("lang", ""),
                "upload_date": metadata.get("upload_date", ""),
                "url": metadata.get("webpage_url", ""),
                "chunk_index": metadata.get("chunk_index"),
                "total_chunks": metadata.get("total_chunks"),
                "source_char_start": metadata.get("source_char_start"),
                "source_char_end": metadata.get("source_char_end"),
                "part_index": metadata.get("part_index"),
                "part_total": metadata.get("part_total"),
                "source": metadata.get("source", "elasticsearch"),
                "text": str(document.page_content or "")[: params.MAX_PASSAGE_CHARS],
            }
        )
    return json.dumps(
        {
            "source": "elasticsearch",
            "query": query.strip(),
            "count": len(results),
            "results": results,
        },
        ensure_ascii=False,
        default=str,
    )
