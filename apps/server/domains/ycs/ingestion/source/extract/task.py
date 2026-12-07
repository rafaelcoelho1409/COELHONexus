"""YCS extraction Celery entrypoints.
Channel and playlist tasks retain their existing domain-service flow. Celery is
sync; each task wraps its async work in `asyncio.run(...)` and reports
progress through `self.update_state(meta=...)`.
"""
from __future__ import annotations
import domains
import infra.celery
from . import service

import asyncio
import time
from typing import Any


logger = infra.celery.service.get_task_logger(__name__)


# Celery tasks (sync wrappers — Celery is sync by default)


@infra.celery.service.app.task(
    bind = True,
    name = "domains.ycs.extract.task.extract_channel",
)
def extract_channel(
    self,
    channel_id:            str,
    max_results:           int              = 0,
    include_transcription: bool             = True,
    languages:             list[str] | None = None,
) -> dict[str, Any]:
    """Extract all channel videos → ES (max_results=0 = all)."""
    logger.info(
        f"[extract_channel] Starting: {channel_id} (max={max_results})",
    )
    self.update_state(
        state = "PROGRESS",
        meta  = {"status": "extracting", "channel_id": channel_id},
    )

    async def _run() -> dict[str, Any]:
        with infra.langfuse.service.session(
            "ycs-extract",
            session_id = self.request.id or "(no-request-id)",
            channel_id = channel_id,
        ), infra.opentelemetry.service.get_tracer().start_as_current_span(
            "ycs.extract.channel",
            attributes = {
                infra.langfuse.keys.KEEP:      True,
                infra.langfuse.keys.KIND:      "workflow_root",
                infra.langfuse.keys.TRACE_NAME:       "ycs.extract.channel",
                "ycs.extract.kind":          "channel",
                "ycs.channel_id":            channel_id,
                "ycs.max_results":           max_results,
                "ycs.include_transcription": include_transcription,
            },
        ):
            return await service.extract_channel_async(
                channel_id, max_results, include_transcription, languages,
            )

    t0 = time.monotonic()
    try:
        result = asyncio.run(_run())
    except Exception:
        domains.ycs.ingestion.source.runtime.metrics.record_ycs_ingest_run(
            kind = "extract_channel", outcome = "error", duration_s = time.monotonic() - t0,
        )
        raise
    domains.ycs.ingestion.source.runtime.metrics.record_ycs_ingest_run(
        kind = "extract_channel", outcome = "ok", duration_s = time.monotonic() - t0,
    )
    logger.info(
        f"[extract_channel] Done: {result.get('total_videos')} videos",
    )
    return result


@infra.celery.service.app.task(
    bind = True,
    name = "domains.ycs.extract.task.extract_playlist",
)
def extract_playlist(
    self,
    playlist_id:           str,
    max_results:           int              = 0,
    include_transcription: bool             = True,
    languages:             list[str] | None = None,
) -> dict[str, Any]:
    """Extract all playlist videos → ES (max_results=0 = all)."""
    logger.info(
        f"[extract_playlist] Starting: {playlist_id} (max={max_results})",
    )
    self.update_state(
        state = "PROGRESS",
        meta  = {"status": "extracting", "playlist_id": playlist_id},
    )

    async def _run() -> dict[str, Any]:
        with infra.langfuse.service.session(
            "ycs-extract", session_id = self.request.id or "(no-request-id)",
        ), infra.opentelemetry.service.get_tracer().start_as_current_span(
            "ycs.extract.playlist",
            attributes = {
                infra.langfuse.keys.KEEP:      True,
                infra.langfuse.keys.KIND:      "workflow_root",
                infra.langfuse.keys.TRACE_NAME:       "ycs.extract.playlist",
                "ycs.extract.kind":          "playlist",
                "ycs.playlist_id":           playlist_id,
                "ycs.max_results":           max_results,
                "ycs.include_transcription": include_transcription,
            },
        ):
            return await service.extract_playlist_async(
                playlist_id, max_results, include_transcription, languages,
            )

    t0 = time.monotonic()
    try:
        result = asyncio.run(_run())
    except Exception:
        domains.ycs.ingestion.source.runtime.metrics.record_ycs_ingest_run(
            kind = "extract_playlist", outcome = "error", duration_s = time.monotonic() - t0,
        )
        raise
    domains.ycs.ingestion.source.runtime.metrics.record_ycs_ingest_run(
        kind = "extract_playlist", outcome = "ok", duration_s = time.monotonic() - t0,
    )
    logger.info(
        f"[extract_playlist] Done: {result.get('total_videos')} videos",
    )
    return result
