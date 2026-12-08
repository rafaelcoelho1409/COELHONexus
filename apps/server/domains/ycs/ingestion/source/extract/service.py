"""ycs/ingestion/source/extract — async I/O orchestration for the 4 yt-dlp metadata paths.

The "Imperative Shell" (per `docs/CODE-CONVENTIONS.md` §4) for the
deprecated `YtDlpExtractor`. Pure logic — argv building, projection,
URL/ID parsing — lives in `domain.py`. Subprocess + semaphore + logging
+ error translation live here.

Public surface (mirrors deprecated `helpers.py:L122-439`):
  extract_video(video_id)      → schemas.VideoMetadata
  extract_batch(video_ids)     → list[schemas.VideoMetadata]    (parallel)
  extract_playlist(playlist_id, max_videos) → schemas.PlaylistResult
  extract_channel(channel_id_or_handle, max_videos) → schemas.ChannelResult

NO PERSISTENCE in this layer — Celery tasks (Wave 4) wrap these calls +
write to Elasticsearch + dispatch the Playwright transcript fetch.
"""

from __future__ import annotations
import domains, infra
import domains.ycs.ingestion.source.indexes.qdrant_index.tasks.task
import domains.ycs.ingestion.ai.graph_extraction.task
from . import domain, params, schemas

import asyncio
import json
import logging
import time
from typing import Any
from collections.abc import Callable


logger = logging.getLogger(__name__)


class YtDlpExtractor:
    """Process-bound singleton; the asyncio.Semaphore caps outbound
    subprocesses across concurrent requests. Holding the instance
    long-lived (vs per-request) is what makes the cap effective.py:L53-546`)."""

    def __init__(
        self,
        max_concurrent: int = params.MAX_CONCURRENT_VIDEOS,
        default_timeout_s: float = params.TIMEOUT_PER_VIDEO_S,
        buffer_limit: int = params.BUFFER_LIMIT_BYTES,
    ) -> None:
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._default_timeout = default_timeout_s
        self._buffer_limit = buffer_limit

    async def _run(
        self,
        args: list[str],
        timeout_s: float | None = None,
    ) -> str:
        """Spawn `yt-dlp ...`, return stdout. Raises `YtDlpTimeoutError` /
        `YtDlpSubprocessError` (both `domains.ycs.source.source.content.errors`) on failure."""
        effective = timeout_s if timeout_s is not None else self._default_timeout
        started = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=self._buffer_limit,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(),
                timeout=effective,
            )
        except TimeoutError:
            proc.kill()
            try:
                await proc.wait()
            except Exception:
                pass
            elapsed = time.monotonic() - started
            logger.info(f"[yt-dlp] TIMEOUT {elapsed:.2f}s limit={effective}s")
            raise domains.ycs.source.source.content.errors.YtDlpTimeoutError(
                f"yt-dlp exceeded {effective}s"
            ) from None

        elapsed = time.monotonic() - started
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace")
            logger.info(
                f"[yt-dlp] FAIL {elapsed:.2f}s rc={proc.returncode} "
                f"stderr={err[:200]!r}"
            )
            raise domains.ycs.source.source.content.errors.YtDlpSubprocessError(
                err, proc.returncode or -1
            )

        logger.info(f"[yt-dlp] OK {elapsed:.2f}s out={len(stdout)} bytes")
        return stdout.decode("utf-8", errors="replace")

    async def extract_video(self, video_id: str) -> schemas.VideoMetadata:
        """Single video, full --dump-json projection."""
        normalized_id = domain.normalize_video_id(video_id)
        async with self._semaphore:
            stdout = await self._run(domain.build_video_args(normalized_id))
        raw = self._parse_json(stdout)
        projection = domain.normalize_full_video(raw)
        return schemas.VideoMetadata.model_validate(projection)

    async def extract_batch(self, video_ids: list[str]) -> list[schemas.VideoMetadata]:
        """Parallel extraction. Per-task failures land as `None` in
        gather's result list — caller filters."""
        videos, _errors = await self.extract_batch_with_errors(video_ids)
        return videos

    async def extract_batch_with_errors(
        self,
        video_ids: list[str],
    ) -> tuple[list[schemas.VideoMetadata], dict[str, str]]:
        """Extract a batch and retain a safe, per-video failure summary."""
        valid, rejected = domain.normalize_video_ids(video_ids)
        if rejected:
            logger.info(f"[yt-dlp:batch] rejected {len(rejected)} unparseable inputs")
        coros = [self._safe_extract_with_error(vid) for vid in valid]
        results = await asyncio.gather(*coros)
        videos = [video for video, _error in results if video is not None]
        errors = {
            video_id: error
            for video_id, (_video, error) in zip(valid, results)
            if error is not None
        }
        return videos, errors

    async def _safe_extract(self, video_id: str) -> schemas.VideoMetadata | None:
        """Per-batch wrapper: log + return None on per-video failure
        rather than tear down the whole gather."""
        video, _error = await self._safe_extract_with_error(video_id)
        return video

    async def _safe_extract_with_error(
        self,
        video_id: str,
    ) -> tuple[schemas.VideoMetadata | None, str | None]:
        try:
            return await self.extract_video(video_id), None
        except (
            domains.ycs.source.source.content.errors.YtDlpTimeoutError,
            domains.ycs.source.source.content.errors.YtDlpSubprocessError,
            domains.ycs.source.source.content.errors.YtDlpJsonParseError,
        ) as e:
            summary = self._metadata_error_summary(e)
            logger.info(f"[yt-dlp:batch] skip {video_id}: {summary}")
            return None, summary

    @staticmethod
    def _metadata_error_summary(error: Exception) -> str:
        """Return useful yt-dlp failure detail without exposing raw stderr."""
        errors = domains.ycs.source.source.content.errors
        if isinstance(error, errors.YtDlpSubprocessError):
            known_reasons = (
                "Requested format is not available",
                "Video unavailable",
                "Private video",
                "Sign in to confirm your age",
                "This video is only available to Music Premium members",
            )
            stderr = error.stderr.casefold()
            for reason in known_reasons:
                if reason.casefold() in stderr:
                    return reason
            return f"yt-dlp exited with code {error.returncode}"
        if isinstance(error, errors.YtDlpTimeoutError):
            return "yt-dlp metadata extraction timed out"
        if isinstance(error, errors.YtDlpJsonParseError):
            return "yt-dlp returned invalid metadata JSON"
        return f"yt-dlp metadata extraction failed ({type(error).__name__})"

    async def extract_playlist(
        self,
        playlist_id: str,
        max_videos: int = 0,
    ) -> schemas.PlaylistResult:
        """Full playlist metadata + per-video projections."""
        normalized_id = domain.normalize_playlist_id(playlist_id)
        args = domain.build_playlist_args(normalized_id, max_videos)
        timeout = domain.aggregate_timeout_s(max_videos)
        async with self._semaphore:
            stdout = await self._run(args, timeout_s=timeout)
        raw = self._parse_json(stdout)
        entries = raw.get("entries") or []
        videos = [
            schemas.VideoMetadata.model_validate(domain.normalize_full_video(e or {}))
            for e in entries
            if (e or {}).get("id")
        ]
        return schemas.PlaylistResult(
            playlist_id=raw.get("id"),
            playlist_title=raw.get("title"),
            playlist_url=f"https://www.youtube.com/playlist?list={normalized_id}",
            playlist_description=raw.get("description"),
            playlist_uploader=raw.get("uploader"),
            playlist_uploader_id=raw.get("uploader_id"),
            playlist_count=raw.get("playlist_count"),
            total_videos=len(videos),
            videos=videos,
        )

    async def extract_channel(
        self,
        channel_id_or_handle: str,
        max_videos: int = 0,
    ) -> schemas.ChannelResult:
        """Full channel metadata + per-video projections."""
        normalized = domain.normalize_channel_id(channel_id_or_handle)
        args = domain.build_channel_args(normalized, max_videos)
        timeout = domain.aggregate_timeout_s(max_videos)
        async with self._semaphore:
            stdout = await self._run(args, timeout_s=timeout)
        raw = self._parse_json(stdout)
        entries = raw.get("entries") or []
        videos = [
            schemas.VideoMetadata.model_validate(domain.normalize_full_video(e or {}))
            for e in entries
            if (e or {}).get("id")
        ]
        url = (
            f"https://www.youtube.com/channel/{normalized}/videos"
            if normalized.startswith("UC")
            else f"https://www.youtube.com/{normalized}/videos"
        )
        return schemas.ChannelResult(
            channel_id=raw.get("id") or normalized,
            channel_title=raw.get("title"),
            channel_url=url,
            channel_uploader=raw.get("uploader"),
            total_videos=len(videos),
            videos=videos,
        )

    @staticmethod
    def _parse_json(stdout: str) -> dict:
        """Translate JSON errors into our domain error type for caller
        translation to HTTPException."""
        try:
            return json.loads(stdout) if stdout.strip() else {}
        except json.JSONDecodeError as e:
            raise domains.ycs.source.source.content.errors.YtDlpJsonParseError(
                str(e)
            ) from e


_extractor: YtDlpExtractor | None = None


def get_extractor() -> YtDlpExtractor:
    """Singleton accessor — mirror of deprecated `helpers.py:get_extractor`."""
    global _extractor
    if _extractor is None:
        _extractor = YtDlpExtractor()
    return _extractor


# Callback signature for live progress emission. The task wrapper
# supplies a closure that pipes payloads into `self.update_state(meta=)`;
# the async impl passes per-stage dicts so the FastHTML poller can show
# the current video metadata + phase counters.
ProgressCb = Callable[[dict[str, Any]], None]


async def dispatch_streaming_totals(
    extract_id: str,
    video_ids: list[str],
    dispatched_ids: list[str],
    include_transcription: bool,
) -> None:
    """Called once, after `_extract_videos_async`'s fetch loop finishes
    dispatching every video's downstream work. Records the Neo4j/Qdrant
    phase totals so `source.runtime.pipeline.service.maybe_finalize` knows when
    the run is actually done, then makes one speculative finalize check
    itself — covering the (unlikely but real) race where every
    dispatched per-video task already finished before this function got
    a chance to correct the totals.

    2026-09-14: totals are corrected down to `len(dispatched_ids)` (K —
    videos that actually got a real per-video/chunk task; excludes
    no-transcript/fetch-failed/index-write-failed videos entirely) —
    was `len(video_ids)` (N, the full requested count), with every
    excluded video synthetically marked "failed" in both phases just
    to make the counters reconcile. That synthetic marking is GONE: a
    video that never had a transcript never reaches Qdrant or Neo4j,
    so counting it as a failure there was misleading (a red/yellow
    pill for a step it was never eligible to run) — it already shows
    correctly as failed/no-transcript in Playwright/ES, where the
    determination actually happened. Every video now counted in K WILL
    naturally report in via a real task, so no workaround is needed to
    make the counters reconcile — `total` is simply seeded to N upfront
    (see `extract_videos_async`, for early progress feedback while
    Playwright is still running) and corrected down to K here.

    A degenerate empty `dispatched_ids` (every requested video failed
    or had no transcript) falls out naturally: totals correct to 0,
    which `get_phase_progress`/`maybe_finalize` already treat as
    trivially done — no separate branch needed."""
    if not include_transcription:
        # Metadata-only run — no downstream work exists. Zero the
        # seeded totals so both stream bars read trivially done
        # instead of dangling at 0/N.
        redis = (
            domains.ycs.ingestion.source.runtime.pipeline.service.build_valkey_client()
        )
        try:
            await domains.ycs.ingestion.source.runtime.pipeline.service.set_phase_total(
                redis, extract_id, "neo4j", 0
            )
            await domains.ycs.ingestion.source.runtime.pipeline.service.set_phase_total(
                redis, extract_id, "qdrant", 0
            )
            await domains.ycs.ingestion.source.runtime.pipeline.service.maybe_finalize(
                redis, extract_id
            )
        finally:
            await redis.close()
        return
    # 2026-09-14: long-video partitioning — `dispatched_ids` holds one
    # entry PER PARTITION (`_on_video_indexed` fires once per
    # partition, not once per original video), but the phase total
    # must count VIDEOS: a video split into 5 partitions should count
    # as 1 toward the total, exactly like an unsplit video, not 5.
    # `mark_video_or_partition_done` (pipeline_task/service.py)
    # aggregates all of a video's partition completions into exactly
    # one `mark_video_done` call for the parent id — this dedupe here
    # is what that single call is measured against.
    dispatched_count = len(
        {
            domains.ycs.ingestion.source.domain.parent_video_id(vid)
            for vid in (dispatched_ids or [])
        }
    )
    redis = domains.ycs.ingestion.source.runtime.pipeline.service.build_valkey_client()
    try:
        # 2026-09-15: PIECE-level total (partitions counted
        # individually) for the Neo4j bar's "K/M pieces" display —
        # `dispatched_ids` itself, undeduped, is exactly that count.
        # Neo4j-only per scope (Qdrant's bar is unchanged); see
        # `source.runtime.pipeline.keys.phase_piece_total_key`.
        await (
            domains.ycs.ingestion.source.runtime.pipeline.service.set_phase_piece_total(
                redis,
                extract_id,
                "neo4j",
                len(dispatched_ids or []),
            )
        )
        (
            neo4j_finished,
            neo4j_total,
        ) = await domains.ycs.ingestion.source.runtime.pipeline.service.set_phase_total(
            redis,
            extract_id,
            "neo4j",
            dispatched_count,
        )
        (
            qdrant_finished,
            qdrant_total,
        ) = await domains.ycs.ingestion.source.runtime.pipeline.service.set_phase_total(
            redis,
            extract_id,
            "qdrant",
            dispatched_count,
        )
        # 2026-09-14: either correction — not a skip-mark any more —
        # can itself be the moment its phase completes: every real
        # video already reported in (finished == the OLD, higher seed)
        # before this call corrected total down to K. Confirmed live
        # this exact race is real for Qdrant (see this function's
        # docstring for the original incident); Neo4j gets the same
        # treatment on the same reasoning even though it's far less
        # likely to actually fire in practice (Neo4j chunk tasks take
        # minutes each — this function normally runs long before any
        # of them could have finished) — correctness here shouldn't
        # depend on that timing being reliably slow.
        qdrant_completed_here = qdrant_total > 0 and qdrant_finished >= qdrant_total
        neo4j_completed_here = neo4j_total > 0 and neo4j_finished >= neo4j_total
        if qdrant_completed_here:
            qdrant = infra.qdrant.service.new_qdrant()
            try:
                # `finalize_qdrant_buffer` re-queues and RAISES on a
                # transient embed/upsert failure (by design — see its
                # docstring). This call has no `mark_video_done`
                # counterpart to protect here (unlike
                # `stream_video_to_qdrant`'s), but an uncaught raise
                # would still propagate out of `_extract_videos_async`
                # and fail the WHOLE otherwise-successful extract_videos
                # task over a drain hiccup. Swallow — the chunks stay
                # re-queued in the buffer for a future Rerun's drain to
                # pick up; this run has already reported its true
                # outcome to Valkey regardless.
                drained = await domains.ycs.ingestion.source.indexes.qdrant_index.service.finalize_qdrant_buffer(
                    redis, qdrant, extract_id
                )
                logger.info(
                    f"[extract_videos] {extract_id}: totals-correction "
                    f"completed the Qdrant phase — drained {drained} "
                    f"remaining point(s)"
                )
                # 2026-09-14: confirmed live — the drain genuinely
                # succeeded (28/28 points really landed in Qdrant) but
                # the bar still showed "0 points", because NO per-video
                # status entry ever recorded them: every one of the K
                # real videos reported `points_upserted: 0` (none of
                # them individually crossed FLUSH_CHUNKS or triggered
                # the drain themselves — the TOTAL correction did), and
                # `get_phase_progress`'s success hint only sums what's
                # in the status hash. Same pattern `qdrant_task/task.py`
                # already uses for its own drain trigger — attach the
                # count to one of the dispatched videos so the sum
                # picks it up.
                if drained and dispatched_ids:
                    await domains.ycs.ingestion.source.runtime.pipeline.service.update_video_extra(
                        redis,
                        extract_id,
                        "qdrant",
                        dispatched_ids[-1],
                        {"points_upserted": drained},
                    )
            except Exception as e:
                logger.warning(
                    f"[extract_videos] {extract_id}: totals-correction "
                    f"Qdrant drain failed (chunks re-queued for a "
                    f"later attempt): {type(e).__name__}: {e}"
                )
            finally:
                await qdrant.close()
        if neo4j_completed_here:
            # 2026-09-14: the WHOLE block, including building the
            # connection, is inside try/except — caught the hard way
            # while testing the Qdrant fix above: `Neo4jGraph(...)`
            # itself can raise (`ServiceUnavailable` etc.) if Neo4j is
            # transiently unreachable at exactly this moment, and an
            # uncaught raise here would crash the WHOLE otherwise-
            # successful extract_videos task over a resolution hiccup
            # — same class of risk the Qdrant drain above already
            # guards against, just missed here on the first pass.
            try:
                phase_progress = await domains.ycs.ingestion.source.runtime.pipeline.service.get_phase_progress(
                    redis,
                    extract_id,
                    "neo4j",
                )
                neo4j_totals = phase_progress.get("result") or {}
                nodes_created = neo4j_totals.get("nodes_created", 0)
                if nodes_created <= 0:
                    logger.info(
                        f"[extract_videos] {extract_id}: totals-correction "
                        "found no Neo4j writes; skipping entity resolution"
                    )
                elif "entities_merged" in neo4j_totals:
                    logger.info(
                        f"[extract_videos] {extract_id}: totals-correction "
                        "found entity resolution already complete"
                    )
                else:
                    async with (
                        domains.ycs.ingestion.source.runtime.pipeline.service.neo4j_resolution_guard(
                            redis,
                            extract_id,
                        ) as resolution_lock
                    ):
                        if not resolution_lock:
                            logger.info(
                                f"[extract_videos] {extract_id}: totals-correction "
                                "entity resolution is already active; skipping duplicate"
                            )
                        else:
                            neo4j_graph = infra.neo4j.service.new_graph(
                                refresh_schema=False
                            )
                            merged = await domains.ycs.ingestion.source.indexes.neo4j_index.service.resolve_entities(
                                neo4j_graph,
                            )
                            if dispatched_ids:
                                await domains.ycs.ingestion.source.runtime.pipeline.service.update_video_extra(
                                    redis,
                                    extract_id,
                                    "neo4j",
                                    dispatched_ids[-1],
                                    {"entities_merged": merged},
                                )
                            logger.info(
                                f"[extract_videos] {extract_id}: totals-correction "
                                f"completed the Neo4j phase — resolution merged "
                                f"{merged} node(s)"
                            )
            except Exception as e:
                logger.warning(
                    f"[extract_videos] {extract_id}: totals-correction "
                    f"entity resolution failed: {type(e).__name__}: {e}"
                )
        await domains.ycs.ingestion.source.runtime.pipeline.service.maybe_finalize(
            redis, extract_id
        )
    finally:
        await redis.close()


# Async implementations (called via asyncio.run from the Celery tasks)
async def extract_videos_async(
    video_ids: list[str],
    include_transcription: bool,
    languages: list[str] | None,
    progress_cb: ProgressCb | None = None,
    extract_id: str | None = None,
) -> dict[str, Any]:
    es = infra.elasticsearch.service.new_es()
    extractor = get_extractor()
    try:
        if progress_cb:
            progress_cb(
                {
                    "phase": "metadata",
                    "current": 0,
                    "total": len(video_ids),
                }
            )
        if extract_id and include_transcription and video_ids:
            # 2026-09-14: seed the streaming phase totals UPFRONT so
            # the Qdrant/Neo4j bars track per-video completions IN
            # PARALLEL with Playwright (instead of sitting at
            # PENDING/0% until this whole function finishes and only
            # then jumping). Seeded to `len(video_ids)` (N, the full
            # requested count — the only number known this early);
            # `_dispatch_streaming_totals` corrects it DOWN to the real
            # dispatched count (K, excluding no-transcript/failed
            # videos) once that's known, at the end.
            try:
                _r = domains.ycs.ingestion.source.runtime.pipeline.service.build_valkey_client()
                try:
                    await domains.ycs.ingestion.source.runtime.pipeline.service.set_phase_total(
                        _r, extract_id, "neo4j", len(video_ids)
                    )
                    await domains.ycs.ingestion.source.runtime.pipeline.service.set_phase_total(
                        _r, extract_id, "qdrant", len(video_ids)
                    )
                finally:
                    await _r.close()
            except Exception as _seed_err:
                logger.warning(
                    f"[extract_videos] streaming totals seed failed: "
                    f"{type(_seed_err).__name__}: {_seed_err}"
                )
        videos = await extractor.extract_batch(video_ids)
        videos_dicts = [
            v.model_dump(exclude_none=False) if hasattr(v, "model_dump") else v
            for v in videos
        ]
        es_metadata = await domains.ycs.ingestion.source.indexes.elasticsearch_index.service.index_videos_to_elasticsearch(
            es, videos_dicts
        )
        # transcript progress callback uses it to surface the most
        # recently completed video to the UI.
        videos_meta_map: dict[str, dict[str, Any]] = {
            v["id"]: domain.project_video_meta(v) for v in videos_dicts if v.get("id")
        }
        # column video list can render with titles + channels
        # immediately — before any transcript fetch finishes. Otherwise
        # the user would stare at video_ids until Phase 1 completes,
        # then suddenly see full metadata. We also stash `all_items`
        # in a closure variable + replay it on every subsequent
        # transcription progress payload (Celery `update_state(meta=)`
        # REPLACES the dict each call — a one-shot emit would be
        # overwritten before the JS poll lands on it).
        all_items = [
            videos_meta_map[vid] for vid in video_ids if vid in videos_meta_map
        ]
        if progress_cb:
            progress_cb(
                {
                    "phase": "metadata_done",
                    "current": 0,
                    "total": len(video_ids),
                    "all_items": all_items,
                }
            )
        es_transcriptions = {"indexed": 0, "failed": 0}
        # 2026-09-14: declared HERE (not inside `if include_transcription:`
        # below) — both are referenced after that block, in the final
        # return dict and in `dispatch_streaming_totals`'s call, which
        # run regardless of `include_transcription`. Python treats a
        # name assigned anywhere in a function as local to the whole
        # function; leaving these to be defined only inside the `if`
        # raised `UnboundLocalError` on a metadata-only
        # (`include_transcription=False`) run.
        dispatched_ids: list[str] = []
        no_transcript_ids: list[str] = []
        if include_transcription:
            valid_ids = [
                v["id"] for v in videos_dicts if v.get("id") and "error" not in v
            ]
            video_metadata = {
                v["id"]: {
                    "channel_id": v.get("channel_id"),
                    "playlist_id": v.get("playlist_id"),
                }
                for v in videos_dicts
                if v.get("id")
            }

            # 2026-09-14: Neo4j no longer gets one Celery task PER VIDEO.
            # Live-tested on a 25-video Capital Global batch: with only
            # 2 total Celery worker slots (shared across every domain)
            # and `extract_videos` itself pinning one slot for its whole
            # run, per-video dispatch left exactly 1 slot for ALL
            # downstream work — 21 videos ran through Neo4j strictly
            # one at a time, throwing away `extract_and_store_graph`'s
            # own internal `domains.ycs.ingestion.source.indexes.neo4j_index.params.EXTRACT_CONCURRENCY`-wide (5) asyncio pool
            # entirely (a pool of width 5 processing 1 document at a
            # time buys nothing). That's a real regression from the
            # PRE-streaming design, where one `ingest_to_neo4j` call
            # processed 5 videos concurrently.
            #
            # Fix: accumulate video ids into a chunk here (in-process —
            # `extract_videos` is the one place already watching every
            # video complete, in order, so no Valkey queue is needed for
            # this) and flush ONE `ingest_to_neo4j` call per chunk, with
            # `batch_size=len(chunk)` so the internal pool width exactly
            # matches the chunk — full concurrency restored, while still
            # starting well before the whole 25-video batch finishes
            # Phase 1 (chunks flush every `domains.ycs.ingestion.source.indexes.neo4j_index.params.EXTRACT_CONCURRENCY` videos,
            # not after all 25). `ingest_to_neo4j` already natively
            # accepts and pools a list — this reverts ONLY the call
            # site back to batching, not the task's own logic.
            #
            # Qdrant stays per-video: its tasks complete in ~0.1-0.5s
            # each (chunk + buffer-push, occasionally a flush) — never
            # the bottleneck, no reason to add chunking complexity there.
            neo4j_chunk: list[str] = []
            _pending_track_tasks: list[asyncio.Task] = []

            def _flush_neo4j_chunk() -> None:
                nonlocal neo4j_chunk
                if not neo4j_chunk:
                    return
                chunk = neo4j_chunk
                neo4j_chunk = []
                neo4j_task = (
                    domains.ycs.ingestion.ai.graph_extraction.task.ingest_to_neo4j.si(
                        chunk,
                        len(chunk),
                        skip_resolution=True,
                        extract_id=extract_id,
                    ).apply_async()
                )
                _track_dispatched(neo4j_task.id)

            def _track_dispatched(task_id: str) -> None:
                # Gathered before this function returns (see the
                # `asyncio.gather` below) instead of pure fire-and-
                # forget — the previous fire-and-forget version showed
                # up live as repeated "Task was destroyed but it is
                # pending" warnings (the event loop tore down before
                # some of these ever got to run), meaning Stop's
                # revoke list was silently incomplete.
                async def _track() -> None:
                    r = domains.ycs.ingestion.source.runtime.pipeline.service.build_valkey_client()
                    try:
                        await domains.ycs.ingestion.source.runtime.pipeline.service.track_dispatched_task(
                            r, extract_id, task_id
                        )
                    finally:
                        await r.close()

                _pending_track_tasks.append(asyncio.ensure_future(_track()))

            def _on_video_indexed(vid: str) -> None:
                # 2026-09-13: fires the instant a video's transcript is
                # safely committed to ES (freshly fetched, OR already
                # cached from a prior run) — dispatches that video's
                # Neo4j + Qdrant streaming work immediately, instead of
                # waiting for the whole batch to clear Phase 1 first.
                # `extract_id` is this task's own id (`self.request.id`,
                # threaded in from `extract_videos`) — the namespace
                # every downstream piece of Valkey bookkeeping shares.
                dispatched_ids.append(vid)
                neo4j_chunk.append(vid)
                if (
                    len(neo4j_chunk)
                    >= domains.ycs.ingestion.source.indexes.neo4j_index.params.EXTRACT_CONCURRENCY
                ):
                    _flush_neo4j_chunk()
                qdrant_task = domains.ycs.ingestion.source.indexes.qdrant_index.tasks.task.stream_video_to_qdrant.si(
                    vid,
                    extract_id,
                ).apply_async()
                _track_dispatched(qdrant_task.id)

            # Per-video status tracking for the Ingest-page video list.
            # The right-column status pill is derived from these lists:
            #   id in failed_ids                → Failed
            #   id == current_item.id (active)  → Processing
            #   id in completed_ids             → Done
            #   else                            → Queued
            completed_ids: list[str] = []
            failed_ids: list[str] = []
            # `no_transcript_ids` tracked separately from `failed_ids`
            # (declared at the top of this function, alongside
            # `dispatched_ids`) — a no-transcript video is never a
            # candidate for ES/Qdrant/Neo4j processing at all (not just
            # "failed" at it), so the drawer table renders it with a
            # distinct "N/A" pill for those 3 columns instead of a
            # misleading red "Failed" one. Playwright's own column is
            # unaffected (still shows via `failed_ids` there — that
            # step IS what made the determination).
            if progress_cb:
                progress_cb(
                    {
                        "phase": "transcription",
                        "current": 0,
                        "total": len(valid_ids),
                        "completed_ids": list(completed_ids),
                        "failed_ids": list(failed_ids),
                        "no_transcript_ids": list(no_transcript_ids),
                        "all_items": all_items,
                    }
                )

            def _per_video_cb(
                done: int,
                total: int,
                video_id: str | None,
                success: bool = True,
                *,
                no_transcript: bool = False,
            ) -> None:
                if not progress_cb:
                    return
                if video_id:
                    if success and video_id not in completed_ids:
                        completed_ids.append(video_id)
                    elif (not success) and video_id not in failed_ids:
                        failed_ids.append(video_id)
                    if no_transcript and video_id not in no_transcript_ids:
                        no_transcript_ids.append(video_id)
                payload: dict[str, Any] = {
                    "phase": "transcription",
                    "current": done,
                    "total": total,
                    "completed_ids": list(completed_ids),
                    "failed_ids": list(failed_ids),
                    "no_transcript_ids": list(no_transcript_ids),
                    "all_items": all_items,
                }
                if video_id and video_id in videos_meta_map:
                    payload["current_item"] = videos_meta_map[video_id]
                progress_cb(payload)

            transcript_service = await domains.ycs.ingestion.source.transcript.service.init_transcript_service(
                max_concurrent=domains.ycs.ingestion.source.transcript.params.MAX_CONCURRENT,
                browser_refresh_interval=10,
                max_retries=3,
            )

            # 2026-09-14: cooperative-cancel — checked once per Playwright
            # chunk (see `domains.ycs.ingestion.source.transcript.service.fetch_transcriptions_batch`'s `cancel_check`
            # param). A fresh client + raw GET per chunk boundary (every
            # ~10 videos) is cheap enough to skip throttling; this is the
            # Stop button's replacement for `revoke(terminate=True)`,
            # which was observed live to wedge Celery's prefork pool
            # (see `source.runtime.pipeline.service.revoke_pipeline_phases`).
            async def _cancel_check() -> bool:
                if not extract_id:
                    return False
                r = domains.ycs.ingestion.source.runtime.pipeline.service.build_valkey_client()
                try:
                    return await domains.ycs.ingestion.source.runtime.pipeline.service.is_pipeline_cancelled(
                        r, extract_id
                    )
                except Exception:
                    return False
                finally:
                    await r.close()

            def _es_index_cb(indexed: int, total: int) -> None:
                # Phase 2 (ElasticSearch) — separate bar from Phase 1
                # (Playwright). Chunk-grained by nature (one bulk write
                # per chunk), so this ticks in jumps, not smoothly.
                #
                # Carries completed_ids/failed_ids/all_items forward from
                # the transcription phase — Celery's update_state REPLACES
                # the meta dict each call, so without this the drawer
                # table's per-video ES column would go blank the instant
                # this phase starts (its own payload has no per-video
                # detail, only phase/current/total).
                if not progress_cb:
                    return
                try:
                    progress_cb(
                        {
                            "phase": "es_indexing",
                            "current": indexed,
                            "total": total,
                            "completed_ids": list(completed_ids),
                            "failed_ids": list(failed_ids),
                            "no_transcript_ids": list(no_transcript_ids),
                            "all_items": all_items,
                        }
                    )
                except Exception as cb_err:
                    logger.warning(
                        f"[extract_videos] es_index progress_cb raised: "
                        f"{type(cb_err).__name__}: {cb_err}"
                    )

            try:
                trans_stats: dict[str, int] = {}
                await domains.ycs.ingestion.source.transcript.service.fetch_transcriptions_batch(
                    valid_ids,
                    transcript_service=transcript_service,
                    es_client=es,
                    languages=languages,
                    video_metadata=video_metadata,
                    progress_cb=_per_video_cb if progress_cb else None,
                    es_progress_cb=_es_index_cb if progress_cb else None,
                    on_video_indexed=_on_video_indexed if extract_id else None,
                    stats=trans_stats,
                    cancel_check=_cancel_check if extract_id else None,
                )
                # 2026-09-13: ES indexing now happens PER-VIDEO inside
                # `domains.ycs.ingestion.source.transcript.service.fetch_transcriptions_batch` itself (each doc is
                # written the instant its video's fetch succeeds, so
                # `_on_video_indexed` can safely trigger downstream
                # Neo4j/Qdrant work against a document guaranteed to
                # already be searchable — `BULK_REFRESH="wait_for"` makes the
                # per-video write block until visible). The bulk
                # re-index that used to happen here on the full
                # `transcription_docs` list would just be re-writing
                # the exact same docs a second time — removed.
                es_transcriptions["indexed"] = trans_stats.get("fetched_ok", 0)
                es_transcriptions["failed"] = trans_stats.get("index_write_failed", 0)
                # Augment ES indexing counters with cache + fetch
                # breakdown so the Ingest hint can show
                # "N cached · M new · K failed".
                es_transcriptions["cached"] = trans_stats.get("cached", 0)
                es_transcriptions["fetch_failed"] = trans_stats.get("fetched_failed", 0)
                es_transcriptions["no_transcript"] = trans_stats.get("no_transcript", 0)
                # Flush whatever's left below the domains.ycs.ingestion.source.indexes.neo4j_index.params.EXTRACT_CONCURRENCY
                # threshold — otherwise a tail of 1-4 videos would never
                # get a Neo4j task at all.
                _flush_neo4j_chunk()
                if _pending_track_tasks:
                    await asyncio.gather(*_pending_track_tasks, return_exceptions=True)
            finally:
                await domains.ycs.ingestion.source.transcript.service.close_transcript_service()
        if extract_id:
            await dispatch_streaming_totals(
                extract_id,
                video_ids,
                dispatched_ids,
                include_transcription,
            )
        return {
            "total_videos": len(videos_dicts),
            "metadata": es_metadata,
            "transcriptions": es_transcriptions,
            # Surface in the final result too, so a JS poll that lands
            # only AFTER Phase 1 reaches SUCCESS (page reload mid-Phase-2/3,
            # late-tab visit) still gets titles to render the right
            # column with names instead of bare video_ids.
            "all_items": all_items,
            "no_transcript_ids": no_transcript_ids,
        }
    finally:
        await es.close()


async def extract_channel_async(
    channel_id: str,
    max_results: int,
    include_transcription: bool,
    languages: list[str] | None,
) -> dict[str, Any]:
    es = infra.elasticsearch.service.new_es()
    extractor = get_extractor()
    try:
        result = await extractor.extract_channel(channel_id, max_results)
        # ChannelResult schema → dict
        result_dict = (
            result.model_dump(exclude_none=False)
            if hasattr(result, "model_dump")
            else result
        )
        videos = result_dict.get("videos", [])
        videos_dicts = [
            v if isinstance(v, dict) else v.model_dump(exclude_none=False)
            for v in videos
        ]
        es_metadata = await domains.ycs.ingestion.source.indexes.elasticsearch_index.service.index_videos_to_elasticsearch(
            es, videos_dicts
        )
        es_transcriptions = {"indexed": 0, "failed": 0}
        if include_transcription:
            valid_ids = [
                v["id"] for v in videos_dicts if v.get("id") and "error" not in v
            ]
            channel_id_val = result_dict.get("channel_id")
            video_metadata = {
                v["id"]: {
                    "channel_id": channel_id_val,
                    "playlist_id": v.get("playlist_id"),
                }
                for v in videos_dicts
                if v.get("id")
            }
            transcript_service = await domains.ycs.ingestion.source.transcript.service.init_transcript_service(
                max_concurrent=domains.ycs.ingestion.source.transcript.params.MAX_CONCURRENT,
                browser_refresh_interval=10,
                max_retries=3,
            )
            try:
                trans_stats: dict[str, int] = {}
                transcription_docs = await domains.ycs.ingestion.source.transcript.service.fetch_transcriptions_batch(
                    valid_ids,
                    transcript_service=transcript_service,
                    es_client=es,
                    languages=languages,
                    video_metadata=video_metadata,
                    stats=trans_stats,
                )
                if transcription_docs:
                    es_transcriptions = await domains.ycs.ingestion.source.indexes.elasticsearch_index.service.index_transcriptions_to_elasticsearch(
                        es,
                        transcription_docs,
                    )
                es_transcriptions["cached"] = trans_stats.get("cached", 0)
                es_transcriptions["fetch_failed"] = trans_stats.get("fetched_failed", 0)
                es_transcriptions["no_transcript"] = trans_stats.get("no_transcript", 0)
            finally:
                await domains.ycs.ingestion.source.transcript.service.close_transcript_service()
        return {
            "channel_id": result_dict.get("channel_id"),
            "channel_name": result_dict.get("channel_title"),
            "total_videos": len(videos_dicts),
            "metadata": es_metadata,
            "transcriptions": es_transcriptions,
        }
    finally:
        await es.close()


async def extract_playlist_async(
    playlist_id: str,
    max_results: int,
    include_transcription: bool,
    languages: list[str] | None,
) -> dict[str, Any]:
    es = infra.elasticsearch.service.new_es()
    extractor = get_extractor()
    try:
        result = await extractor.extract_playlist(playlist_id, max_results)
        result_dict = (
            result.model_dump(exclude_none=False)
            if hasattr(result, "model_dump")
            else result
        )
        videos = result_dict.get("videos", [])
        videos_dicts = [
            v if isinstance(v, dict) else v.model_dump(exclude_none=False)
            for v in videos
        ]
        es_metadata = await domains.ycs.ingestion.source.indexes.elasticsearch_index.service.index_videos_to_elasticsearch(
            es, videos_dicts
        )
        es_transcriptions = {"indexed": 0, "failed": 0}
        if include_transcription:
            valid_ids = [
                v["id"] for v in videos_dicts if v.get("id") and "error" not in v
            ]
            playlist_id_val = result_dict.get("playlist_id")
            video_metadata = {
                v["id"]: {
                    "channel_id": v.get("channel_id"),
                    "playlist_id": playlist_id_val,
                }
                for v in videos_dicts
                if v.get("id")
            }
            transcript_service = await domains.ycs.ingestion.source.transcript.service.init_transcript_service(
                max_concurrent=domains.ycs.ingestion.source.transcript.params.MAX_CONCURRENT,
                browser_refresh_interval=10,
                max_retries=3,
            )
            try:
                trans_stats: dict[str, int] = {}
                transcription_docs = await domains.ycs.ingestion.source.transcript.service.fetch_transcriptions_batch(
                    valid_ids,
                    transcript_service=transcript_service,
                    es_client=es,
                    languages=languages,
                    video_metadata=video_metadata,
                    stats=trans_stats,
                )
                if transcription_docs:
                    es_transcriptions = await domains.ycs.ingestion.source.indexes.elasticsearch_index.service.index_transcriptions_to_elasticsearch(
                        es,
                        transcription_docs,
                    )
                es_transcriptions["cached"] = trans_stats.get("cached", 0)
                es_transcriptions["fetch_failed"] = trans_stats.get("fetched_failed", 0)
                es_transcriptions["no_transcript"] = trans_stats.get("no_transcript", 0)
            finally:
                await domains.ycs.ingestion.source.transcript.service.close_transcript_service()
        return {
            "playlist_id": result_dict.get("playlist_id"),
            "playlist_title": result_dict.get("playlist_title"),
            "total_videos": len(videos_dicts),
            "metadata": es_metadata,
            "transcriptions": es_transcriptions,
        }
    finally:
        await es.close()
