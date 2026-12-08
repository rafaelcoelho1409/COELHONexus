"""ycs/ingestion/source/indexes/qdrant_index/tasks — ES transcripts → chunk → embed → Qdrant upsert + cache invalidate."""

from __future__ import annotations
import domains, infra
import infra.celery
from ....chunking import params as chunking_params
from . import service

import asyncio
from typing import Any

logger = infra.celery.service.get_task_logger(__name__)


def _trace_result(result: dict[str, Any]) -> dict[str, Any]:
    """Keep ingestion trace output to bounded counts and status fields."""
    fields = (
        "total_transcripts",
        "total_chunks",
        "points_upserted",
        "videos_unchanged",
    )
    summary = {
        key: value
        for key in fields
        if type(value := result.get(key)) in (int, float, bool)
    }
    if result.get("error"):
        summary["has_error"] = True
    return summary


@infra.celery.service.app.task(
    bind=True,
    name="coelhonexus.ycs.ingestion.qdrant.index_transcripts",
)
def ingest_to_qdrant(
    self,
    video_ids: list[str] | None = None,
    chunk_size: int = chunking_params.CHUNK_SIZE_CHARS,
    chunk_overlap: int = chunking_params.CHUNK_OVERLAP_CHARS,
    collection_name: str | None = None,
) -> dict[str, Any]:
    """Stream ES transcripts → chunk → embed → Qdrant upsert.

    `collection_name` (2026-09-15) — override for
    `domains.ycs.ingestion.source.indexes.qdrant_index.migration`'s re-embed job, which targets a
    fresh versioned staging collection instead of the live one. `None`
    (every other caller) creates or uses the physical collection for the
    configured embedding model and dimensions, while maintaining the stable
    `QDRANT_COLLECTION` alias for retrieval."""
    logger.info(
        f"[ingest_to_qdrant] Starting: video_ids={video_ids}, chunk_size={chunk_size}",
    )
    self.update_state(state="PROGRESS", meta={"phase": "init"})

    def _progress(payload: dict[str, Any]) -> None:
        self.update_state(state="PROGRESS", meta=payload)

    async def _run() -> dict[str, Any]:
        with (
            infra.langfuse.service.session(
                "coelhonexus.ycs.ingestion.qdrant",
                session_id=self.request.id or "(no-request-id)",
            ),
            infra.opentelemetry.service.get_tracer().start_as_current_span(
                "coelhonexus.ycs.ingestion.qdrant.index_transcripts",
                attributes={
                    infra.langfuse.keys.KEEP: True,
                    infra.langfuse.keys.KIND: "workflow_root",
                    infra.langfuse.keys.TRACE_NAME: "coelhonexus.ycs.ingestion.qdrant.index_transcripts",
                    infra.langfuse.keys.OBS_META_WORKFLOW: "coelhonexus.ycs.ingestion.qdrant",
                    "coelhonexus.ycs.ingestion.qdrant.kind": "qdrant",
                    "coelhonexus.ycs.ingestion.qdrant.chunk_size": int(chunk_size),
                    "coelhonexus.ycs.ingestion.qdrant.chunk_overlap": int(
                        chunk_overlap
                    ),
                    "coelhonexus.ycs.ingestion.qdrant.video_count": len(
                        video_ids or []
                    ),
                },
            ),
        ):
            infra.langfuse.service.set_current_span_langfuse_io(
                input_data={
                    "kind": "qdrant",
                    "video_count": len(video_ids or []),
                    "chunk_size": chunk_size,
                    "chunk_overlap": chunk_overlap,
                    "task_id": self.request.id or "",
                }
            )
            infra.langfuse.service.set_current_span_langfuse_trace_metadata(
                {
                    "pipeline": "coelhonexus.ycs.ingestion.qdrant",
                    "kind": "qdrant",
                    "task_id": self.request.id or "",
                    "video_count": len(video_ids or []),
                }
            )
            infra.langfuse.service.set_current_span_langfuse_observation_metadata(
                {
                    "kind": "qdrant",
                    "video_count": len(video_ids or []),
                }
            )
            es = infra.elasticsearch.service.new_es()
            qdrant = infra.qdrant.service.new_qdrant()
            try:
                try:
                    _kwargs: dict[str, Any] = {
                        "es": es,
                        "qdrant": qdrant,
                        "video_ids": video_ids,
                        "chunk_size": chunk_size,
                        "chunk_overlap": chunk_overlap,
                        "progress_cb": _progress,
                    }
                    if collection_name:
                        _kwargs["collection_name"] = collection_name
                    result = await domains.ycs.ingestion.source.indexes.qdrant_index.service.ingest_to_qdrant(
                        **_kwargs
                    )
                except Exception as e:
                    infra.langfuse.service.set_current_span_langfuse_io(
                        output_data={
                            "status": "failed",
                            "kind": "qdrant",
                            "task_id": self.request.id or "",
                            "error_type": type(e).__name__,
                        }
                    )
                    raise
                infra.langfuse.service.set_current_span_langfuse_io(
                    output_data={
                        "status": "done",
                        "kind": "qdrant",
                        "task_id": self.request.id or "",
                        **_trace_result(result),
                    }
                )
                return result
            finally:
                await qdrant.close()
                await es.close()

    result = asyncio.run(_run())
    logger.info(f"[ingest_to_qdrant] Done: {result}")
    return result


@infra.celery.service.app.task(
    bind=True,
    name="coelhonexus.ycs.ingestion.qdrant.index_video_transcript",
)
def stream_video_to_qdrant(
    self,
    video_id: str,
    extract_id: str,
    chunk_size: int = chunking_params.CHUNK_SIZE_CHARS,
    chunk_overlap: int = chunking_params.CHUNK_OVERLAP_CHARS,
) -> dict[str, Any]:
    """Celery adapter for the reusable streaming Qdrant worker."""
    result = asyncio.run(
        service.stream_video_to_qdrant_async(
            video_id,
            extract_id,
            chunk_size,
            chunk_overlap,
        )
    )
    logger.info(f"[stream_video_to_qdrant] {extract_id}: {video_id} done: {result}")
    return result


@infra.celery.service.app.task(
    bind=True,
    name="coelhonexus.ycs.ask.cache.invalidate_search",
)
def invalidate_cache(self) -> dict[str, Any]:
    """Clear all RAG search cache after new data ingestion."""

    async def _run() -> None:
        async with infra.valkey.service.client() as r:
            await domains.ycs.ask.source.cache.service.invalidate_cache(r)

    asyncio.run(_run())
    return {"status": "cache_cleared"}
