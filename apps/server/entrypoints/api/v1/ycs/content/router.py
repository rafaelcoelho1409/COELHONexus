"""ycs/content — sync yt-dlp search + Celery dispatchers for video/channel/playlist ingestion.
yt-dlp errors translate to 502 (subprocess failure) / 504 (timeout)."""
from __future__ import annotations
import domains, infra
import domains.ycs.ingestion.extract.task
import domains.bd.rag.embedding_migration.service
from . import service

import asyncio
import logging
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request


router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/search", response_model = domains.ycs.source.content.schemas.SearchResponse)
async def search_videos(payload: domains.ycs.source.content.schemas.SearchRequest) -> domains.ycs.source.content.schemas.SearchResponse:
    """Synchronous yt-dlp `ytsearch*` — returns snippets, no persistence."""
    svc = domains.ycs.source.content.service.get_search_service()
    try:
        return await svc.search(payload)
    except domains.ycs.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code = 504, detail = str(e))
    except domains.ycs.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code = 502,
            detail = f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code = 502, detail = f"yt-dlp output not JSON: {e}",
        )


@router.post("/videos")
async def get_videos(payload: domains.ycs.ingestion.extract.schemas.VideosRequest) -> dict:
    """Extract specific videos → ES (Celery). Bare extract only; the Videos tab uses `/videos/pipeline`.

    2026-09-15: "bare" is about the API SHAPE, not behavior — `extract_videos`
    (the Celery task, shared verbatim with `/videos/pipeline`) always uses
    its own task id as `extract_id` and self-dispatches per-video Qdrant/
    Neo4j streaming work once `include_transcription=True`, regardless of
    which endpoint fired it. Needs the same gate as every other entry
    point that can write to Qdrant."""
    if not payload.video_ids:
        raise HTTPException(
            status_code = 400, detail = "video_ids is required",
        )
    await service._raise_if_embedding_migration_needed(payload.include_transcription)
    task = domains.ycs.ingestion.extract.task.extract_videos.delay(
        payload.video_ids,
        payload.include_transcription,
        payload.transcription_languages,
    )
    infra.opentelemetry.service.tag_celery_task(task.id)
    return {
        "task_id":  task.id,
        "status":   "queued",
        "endpoint": f"/api/v1/ycs/admin/task/{task.id}",
    }


@router.post("/videos/pipeline")
async def get_videos_pipeline(
    payload: domains.ycs.ingestion.extract.schemas.VideosRequest, request: Request,
) -> dict:
    """Full 3-phase pipeline (extract → Qdrant → Neo4j → invalidate). Chained at the API layer so
    each phase reports its own progress. Snapshots params to Valkey to enable Rerun."""
    if not payload.video_ids:
        raise HTTPException(
            status_code = 400, detail = "video_ids is required",
        )
    await service._raise_if_embedding_migration_needed(payload.include_transcription)
    phases = domains.ycs.ingestion.pipeline_task.service.dispatch_videos_pipeline(
        video_ids             = payload.video_ids,
        include_transcription = payload.include_transcription,
        languages             = payload.transcription_languages,
    )
    await domains.ycs.ingestion.pipeline_task.service.persist_pipeline_state(
        getattr(request.app.state, "valkey_aio", None),
        extract_id            = phases.get("extract", ""),
        video_ids             = payload.video_ids,
        include_transcription = payload.include_transcription,
        languages             = payload.transcription_languages,
        phases                = phases,
    )
    return {
        "status":     "queued",
        "phases":     phases,
        "video_ids":  payload.video_ids,
        "endpoint":   "/api/v1/ycs/admin/pipeline",
    }


@router.post("/videos/pipeline/{extract_id}/rerun")
async def rerun_videos_pipeline(extract_id: str, request: Request) -> dict:
    """Re-fire the 3-phase chain from the Valkey snapshot of a prior dispatch (24h TTL).
    Phase A skips existing ES transcripts; Phase B re-upserts (idempotent); Phase C skips tagged video_ids."""
    state = await domains.ycs.ingestion.pipeline_task.service.load_pipeline_state(
        getattr(request.app.state, "valkey_aio", None),
        extract_id,
    )
    if not state:
        raise HTTPException(
            status_code = 404,
            detail      = (
                f"No saved pipeline state for {extract_id} — the rerun "
                f"window (24h) expired or the id is unknown."
            ),
        )
    await service._raise_if_embedding_migration_needed(state.get("include_transcription", True))
    phases = domains.ycs.ingestion.pipeline_task.service.dispatch_videos_pipeline(
        video_ids             = state["video_ids"],
        include_transcription = state.get("include_transcription", True),
        languages             = state.get("languages"),
    )
    await domains.ycs.ingestion.pipeline_task.service.persist_pipeline_state(
        getattr(request.app.state, "valkey_aio", None),
        extract_id            = phases.get("extract", ""),
        video_ids             = state["video_ids"],
        include_transcription = state.get("include_transcription", True),
        languages             = state.get("languages"),
        phases                = phases,
    )
    return {
        "status":    "queued",
        "phases":    phases,
        "video_ids": state["video_ids"],
        "rerun_of":  extract_id,
    }


@router.post("/videos/pipeline/{extract_id}/replay/{node_id}", status_code=202)
async def replay_videos_pipeline_node(extract_id: str, node_id: str, request: Request) -> dict:
    """Replay the selected YCS graph node using its durable per-chunk LangGraph checkpoint."""
    redis = getattr(request.app.state, "valkey_aio", None)
    state = await domains.ycs.ingestion.pipeline_task.service.load_pipeline_state(redis, extract_id)
    if not state or not state.get("video_ids"):
        raise HTTPException(status_code=404, detail="Saved pipeline inputs are unavailable for this run")
    if node_id not in {"playwright", "elasticsearch", "qdrant", "neo4j"}:
        raise HTTPException(status_code=404, detail="Unknown YCS ingestion node")
    checkpoint_extract_id = state.get("checkpoint_extract_id") or extract_id
    try:
        def read_previous_task() -> tuple[str, Any]:
            previous = infra.celery.service.get_result(extract_id)
            return previous.state, previous.result if previous.state == "SUCCESS" else None

        task_state, previous_result = await asyncio.to_thread(read_previous_task)
        if task_state not in {"SUCCESS", "FAILURE", "REVOKED"}:
            raise ValueError("wait for the active YCS ingestion task to finish before replaying a node")
        if redis is not None:
            current_phases = await asyncio.gather(*(
                domains.ycs.ingestion.pipeline_task.service.get_phase_progress(redis, extract_id, phase)
                for phase in ("qdrant", "neo4j")
            ))
            if any(phase.get("state") == "PROGRESS" for phase in current_phases):
                raise ValueError("stop the active YCS ingestion run before replaying a node")
        await domains.ycs.ingestion.ai.service.validate_replay_checkpoints(
            state["video_ids"],
            checkpoint_extract_id,
            node_id,
            infra.postgres.service.get_checkpointer(),
        )
        await service._raise_if_embedding_migration_needed(state.get("include_transcription", True))
        replay_extract_id = str(uuid.uuid4())
        preserved_node_progress = (
            previous_result.get("node_progress")
            if isinstance(previous_result, dict) and isinstance(previous_result.get("node_progress"), dict)
            else None
        )
        if node_id == "qdrant":
            await domains.ycs.ingestion.pipeline_task.service.copy_phase_progress(
                redis, extract_id, replay_extract_id, "neo4j",
            )
        elif node_id == "neo4j":
            await domains.ycs.ingestion.pipeline_task.service.copy_phase_progress(
                redis, extract_id, replay_extract_id, "qdrant",
            )
        await domains.ycs.ingestion.pipeline_task.service.wipe_video_stage_outputs(
            state["video_ids"],
            node_id,
            getattr(request.app.state, "neo4j_graph", None),
        )
        task = domains.ycs.ingestion.extract.task.extract_videos.apply_async(
            task_id=replay_extract_id,
            args=(
                state["video_ids"],
                state.get("include_transcription", True),
                state.get("languages"),
                node_id,
                checkpoint_extract_id,
                preserved_node_progress,
            ),
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception as error:
        logger.exception("[ycs:pipeline] unable to replay node %s for %s", node_id, extract_id)
        raise HTTPException(status_code=503, detail="Unable to queue the pipeline node replay") from error
    phases = {"extract": replay_extract_id, "qdrant": replay_extract_id, "neo4j": replay_extract_id, "invalidate": ""}
    await domains.ycs.ingestion.pipeline_task.service.persist_pipeline_state(
        redis,
        extract_id=replay_extract_id,
        video_ids=state["video_ids"],
        include_transcription=state.get("include_transcription", True),
        languages=state.get("languages"),
        phases=phases,
        checkpoint_extract_id=checkpoint_extract_id,
    )
    infra.opentelemetry.service.tag_celery_task(task.id)
    return {
        "status": "queued",
        "phases": phases,
        "video_ids": state["video_ids"],
        "replay_of": extract_id,
        "replay_from_node": node_id,
    }


@router.get("/videos/pipeline/{extract_id}/state")
async def get_videos_pipeline_state(
    extract_id: str, request: Request,
) -> dict:
    """Return the saved dispatch state for a pipeline. Used to rehydrate `video_ids`+`phases` after
    page refresh or cross-tab navigation. 404 after the 24h Valkey TTL."""
    state = await domains.ycs.ingestion.pipeline_task.service.load_pipeline_state(
        getattr(request.app.state, "valkey_aio", None),
        extract_id,
    )
    if not state:
        raise HTTPException(
            status_code = 404,
            detail = (
                f"No saved state for {extract_id} — already expired "
                "(24h TTL) or unknown."
            ),
        )
    return state


@router.post("/videos/pipeline/{extract_id}/wipe")
async def wipe_videos_pipeline(extract_id: str, request: Request) -> dict:
    """Wipe artifacts for `extract_id`, then revoke in-flight phases (wipe first, revoke second).
    Without revoke a mid-LLM-call Phase 3 writes orphan Document nodes the next Retry's skip-check finds.
    `__Entity__` nodes left intact — may be shared across other videos.

    Sets the cooperative-cancel flag too (best-effort — a task already
    past its next checkpoint won't see it before the hard revoke below
    lands anyway), but keeps `terminate=True`: unlike Stop, Wipe has a
    correctness requirement (no orphan writes after data is deleted)
    that cooperative-only cancellation can't guarantee — a task stuck
    mid-LLM-call between checkpoints would otherwise finish and write
    after the wipe already ran."""
    redis = getattr(request.app.state, "valkey_aio", None)
    state = await domains.ycs.ingestion.pipeline_task.service.load_pipeline_state(redis, extract_id)
    if not state or not state.get("video_ids"):
        raise HTTPException(
            status_code = 404,
            detail      = (
                f"No saved pipeline state for {extract_id} — already "
                f"expired (24h TTL) or unknown."
            ),
        )
    if redis is not None:
        await domains.ycs.ingestion.pipeline_task.service.request_cancel(redis, extract_id)
    summary = await domains.ycs.ingestion.pipeline_task.service.wipe_videos_data(
        video_ids   = state["video_ids"],
        neo4j_graph = getattr(request.app.state, "neo4j_graph", None),
    )
    # `extract` is the only real static task id left — the per-video
    # streaming fan-out means Neo4j/Qdrant have no fixed ids to revoke;
    # `get_dispatched_task_ids` reads back every per-video task id
    # `extract/task.py` recorded as it fired them (best-effort tracking
    # — see that module's `_on_video_indexed`).
    phases: dict[str, str] = state.get("phases", {})
    phase_ids = [phases.get("extract", ""), phases.get("invalidate", "")]
    phase_ids.extend(
        await domains.ycs.ingestion.pipeline_task.service.get_dispatched_task_ids(redis, extract_id) if redis else [],
    )
    revoke_outcomes = domains.ycs.ingestion.pipeline_task.service.revoke_pipeline_phases(phase_ids, terminate = True)
    return {
        "status":          "wiped",
        "summary":         summary,
        "revoke_outcomes": revoke_outcomes,
    }


@router.post("/videos/pipeline/{extract_id}/stop")
async def stop_videos_pipeline(extract_id: str, request: Request) -> dict:
    """Cooperatively cancel `extract_id`: sets a Valkey flag `domains.ycs.ingestion.extract.task.extract_videos`'
    Playwright chunk loop and `ingest_to_neo4j`'s retry-pass loop poll at safe
    checkpoints, then revokes (non-terminating) any phase/per-video task still
    queued but not yet started. Preserves SUCCESS-state phases; idempotent
    Qdrant upserts and Neo4j skip-on-video_id let a rerun pick up cleanly.

    2026-09-14: no longer sends SIGTERM to already-running tasks — that
    was observed live to wedge Celery's prefork pool (see
    `pipeline_task.service.revoke_pipeline_phases` docstring for the
    full incident). A task already past its last checkpoint when Stop
    is clicked finishes that unit of work (one Playwright chunk of up
    to 10 videos, or one Neo4j retry pass) before noticing the flag —
    bounded, not indefinite."""
    redis = getattr(request.app.state, "valkey_aio", None)
    state = await domains.ycs.ingestion.pipeline_task.service.load_pipeline_state(redis, extract_id)
    if not state or not state.get("phases"):
        raise HTTPException(
            status_code = 404,
            detail      = (
                f"No saved pipeline state for {extract_id} — already "
                f"expired (24h TTL) or unknown."
            ),
        )
    if redis is not None:
        await domains.ycs.ingestion.pipeline_task.service.request_cancel(redis, extract_id)
    phases: dict[str, str] = state["phases"]
    phase_ids = [phases.get("extract", ""), phases.get("invalidate", "")]
    phase_ids.extend(
        await domains.ycs.ingestion.pipeline_task.service.get_dispatched_task_ids(redis, extract_id) if redis else [],
    )
    outcomes = domains.ycs.ingestion.pipeline_task.service.revoke_pipeline_phases(phase_ids, terminate = False)
    return {
        "status":   "cancel_requested",
        "phases":   phases,
        "outcomes": outcomes,
    }


@router.get("/videos/preview", response_model = domains.ycs.source.content.schemas.EnumerationResponse)
async def preview_videos(
    ids:    str,
    limit:  int = 100,
    offset: int = 0,
) -> domains.ycs.source.content.schemas.EnumerationResponse:
    """yt-dlp metadata fetch for a comma-separated `ids=` list. Same `domains.ycs.source.content.schemas.EnumerationResponse` shape
    as channel/playlist so picker.js renders all three tabs with one shared module."""
    video_ids = [v.strip() for v in (ids or "").split(",") if v.strip()]
    if not video_ids:
        raise HTTPException(
            status_code = 400, detail = "ids is required (comma-separated)",
        )
    svc = domains.ycs.source.content.service.get_search_service()
    try:
        return await svc.preview_videos(
            video_ids = video_ids, limit = limit, offset = offset,
        )
    except domains.ycs.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code = 504, detail = str(e))
    except domains.ycs.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code = 502,
            detail = f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code = 502, detail = f"yt-dlp output not JSON: {e}",
        )


@router.get("/channel/videos", response_model = domains.ycs.source.content.schemas.EnumerationResponse)
async def enumerate_channel_videos(
    id:     str,
    limit:  int = 100,
    offset: int = 0,
) -> domains.ycs.source.content.schemas.EnumerationResponse:
    """Paginated channel video listing. Resolves any input shape (bare `UC…`, `@handle`, URL) to
    the uploads playlist for cheapest pagination. `total=None` when yt-dlp can't surface `playlist_count`."""
    svc = domains.ycs.source.content.service.get_search_service()
    try:
        return await svc.enumerate_videos(
            source = "channel", raw_input = id,
            limit  = limit, offset = offset,
        )
    except domains.ycs.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code = 504, detail = str(e))
    except domains.ycs.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code = 502,
            detail = f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code = 502, detail = f"yt-dlp output not JSON: {e}",
        )
    except ValueError as e:
        raise HTTPException(status_code = 400, detail = str(e))


@router.get("/playlist/videos", response_model = domains.ycs.source.content.schemas.EnumerationResponse)
async def enumerate_playlist_videos(
    id:     str,
    limit:  int = 100,
    offset: int = 0,
) -> domains.ycs.source.content.schemas.EnumerationResponse:
    """Paginated playlist video listing. Accepts bare `PL…`/`UU…`, full `playlist?list=…`, or `watch?v=…&list=…` URLs."""
    svc = domains.ycs.source.content.service.get_search_service()
    try:
        return await svc.enumerate_videos(
            source = "playlist", raw_input = id,
            limit  = limit, offset = offset,
        )
    except domains.ycs.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code = 504, detail = str(e))
    except domains.ycs.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code = 502,
            detail = f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code = 502, detail = f"yt-dlp output not JSON: {e}",
        )
    except ValueError as e:
        raise HTTPException(status_code = 400, detail = str(e))


@router.post("/channel/pipeline")
async def channel_pipeline(
    payload: domains.ycs.ingestion.extract.schemas.ChannelPipelineRequest, request: Request,
) -> dict:
    """Enumerate ALL channel videos server-side, then dispatch the 3-phase pipeline. Bypasses the 100-per-page picker cap."""
    svc = domains.ycs.source.content.service.get_search_service()
    try:
        video_ids = await svc.enumerate_all_video_ids(
            source = "channel", raw_input = payload.channel_id,
        )
    except domains.ycs.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code = 504, detail = str(e))
    except domains.ycs.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code = 502,
            detail = f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except ValueError as e:
        raise HTTPException(status_code = 400, detail = str(e))
    if not video_ids:
        raise HTTPException(
            status_code = 404,
            detail = f"No videos found in channel {payload.channel_id!r}",
        )
    await service._raise_if_embedding_migration_needed(payload.include_transcription)
    phases = domains.ycs.ingestion.pipeline_task.service.dispatch_videos_pipeline(
        video_ids             = video_ids,
        include_transcription = payload.include_transcription,
        languages             = payload.transcription_languages,
    )
    await domains.ycs.ingestion.pipeline_task.service.persist_pipeline_state(
        getattr(request.app.state, "valkey_aio", None),
        extract_id            = phases.get("extract", ""),
        video_ids             = video_ids,
        include_transcription = payload.include_transcription,
        languages             = payload.transcription_languages,
        phases                = phases,
    )
    return {
        "status":    "queued",
        "phases":    phases,
        "video_ids": video_ids,
        "endpoint":  "/api/v1/ycs/admin/pipeline",
    }


@router.post("/playlist/pipeline")
async def playlist_pipeline(
    payload: domains.ycs.ingestion.extract.schemas.PlaylistPipelineRequest, request: Request,
) -> dict:
    """Enumerate ALL playlist videos server-side, then dispatch the 3-phase pipeline."""
    svc = domains.ycs.source.content.service.get_search_service()
    try:
        video_ids = await svc.enumerate_all_video_ids(
            source = "playlist", raw_input = payload.playlist_id,
        )
    except domains.ycs.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code = 504, detail = str(e))
    except domains.ycs.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code = 502,
            detail = f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except ValueError as e:
        raise HTTPException(status_code = 400, detail = str(e))
    if not video_ids:
        raise HTTPException(
            status_code = 404,
            detail = f"No videos found in playlist {payload.playlist_id!r}",
        )
    await service._raise_if_embedding_migration_needed(payload.include_transcription)
    phases = domains.ycs.ingestion.pipeline_task.service.dispatch_videos_pipeline(
        video_ids             = video_ids,
        include_transcription = payload.include_transcription,
        languages             = payload.transcription_languages,
    )
    await domains.ycs.ingestion.pipeline_task.service.persist_pipeline_state(
        getattr(request.app.state, "valkey_aio", None),
        extract_id            = phases.get("extract", ""),
        video_ids             = video_ids,
        include_transcription = payload.include_transcription,
        languages             = payload.transcription_languages,
        phases                = phases,
    )
    return {
        "status":    "queued",
        "phases":    phases,
        "video_ids": video_ids,
        "endpoint":  "/api/v1/ycs/admin/pipeline",
    }


@router.post("/channel")
async def get_channel_videos(payload: domains.ycs.ingestion.extract.schemas.ChannelRequest) -> dict:
    """Extract all channel videos → ES (Celery). `max_results=0` fetches ALL videos."""
    task = domains.ycs.ingestion.extract.task.extract_channel.delay(
        payload.channel_id,
        payload.max_results,
        payload.include_transcription,
        payload.transcription_languages,
    )
    infra.opentelemetry.service.tag_celery_task(task.id)
    return {
        "task_id":  task.id,
        "status":   "queued",
        "endpoint": f"/api/v1/ycs/admin/task/{task.id}",
    }


@router.post("/playlist")
async def get_playlist_videos(payload: domains.ycs.ingestion.extract.schemas.PlaylistRequest) -> dict:
    """Extract all playlist videos → ES (Celery). `max_results=0` fetches ALL videos."""
    task = domains.ycs.ingestion.extract.task.extract_playlist.delay(
        payload.playlist_id,
        payload.max_results,
        payload.include_transcription,
        payload.transcription_languages,
    )
    infra.opentelemetry.service.tag_celery_task(task.id)
    return {
        "task_id":  task.id,
        "status":   "queued",
        "endpoint": f"/api/v1/ycs/admin/task/{task.id}",
    }


@router.get("/embedding-migration/status")
async def embedding_migration_status(request: Request) -> dict:
    """Whether a migration is needed and/or already running — same check
    `_raise_if_embedding_migration_needed` uses, exposed read-only for the
    Settings/Ingestion page to show a banner before the user even tries
    to dispatch anything."""

    qdrant = service._build_qdrant()
    try:
        mismatch = await domains.ycs.ingestion.embedding_migration.service.check_migration_needed(qdrant, domains.settings.embeddings.service.get_configured_model())
        video_active_collection = await domains.ycs.ingestion.embedding_migration.service.get_active_collection_name(qdrant)
    finally:
        await qdrant.close()
    redis = getattr(request.app.state, "valkey_aio", None)
    state = await domains.ycs.ingestion.embedding_migration.service.get_migration_state(redis) if redis is not None else None
    book_migration = await domains.bd.rag.embedding_migration.service.inspect_status(redis)
    return {
        "needed":            mismatch is not None,
        "mismatch":          mismatch,
        "state":             state,
        "active_collection": book_migration["active_collection"],
        "video_active_collection": video_active_collection,
        "embedding_connected": book_migration["connected"],
        "book_migration":    book_migration,
    }


@router.post("/embedding-migration/start")
async def embedding_migration_start(request: Request) -> dict:
    """Dispatch the re-embed job. 404 if nothing actually needs
    migrating (avoids a spurious re-embed if the user double-clicks
    after the gate already cleared)."""

    redis = getattr(request.app.state, "valkey_aio", None)
    if redis is None:
        raise HTTPException(status_code = 503, detail = "Valkey unavailable")
    book_migration = await domains.bd.rag.embedding_migration.service.inspect_status(redis)
    book_state = None
    if book_migration["needed"]:
        try:
            book_state = await domains.bd.rag.embedding_migration.service.start_migration(redis)
        except ValueError as error:
            raise HTTPException(status_code = 409, detail = str(error)) from error

    qdrant = service._build_qdrant()
    state = None
    try:
        to_model = domains.settings.embeddings.service.get_configured_model()
        mismatch = await domains.ycs.ingestion.embedding_migration.service.check_migration_needed(qdrant, to_model)
        if mismatch is not None:
            dimensions, _ = await domains.ycs.ingestion.embeddings.service.get_embedding_info()
            state = await domains.ycs.ingestion.embedding_migration.service.dispatch_migration(
                redis, qdrant,
                from_model = mismatch["from_model"], to_model = to_model, dimensions = dimensions,
            )
    finally:
        await qdrant.close()
    if state is None and book_state is None:
        raise HTTPException(
            status_code = 404,
            detail = "No embedding migration is needed.",
        )
    task_id = (state or {}).get("task_id") or (book_state or {}).get("task_id", "")
    return {
        "status":   "queued",
        "state":    state,
        "book_state": book_state,
        "endpoint": f"/api/v1/ycs/admin/task/{task_id}",
    }
