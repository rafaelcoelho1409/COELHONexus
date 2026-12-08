"""ycs/ingestion/source/runtime/pipeline — Celery chain wrapper for the full channel pipeline.
ONE task: `full_channel_pipeline(channel_id, max_results, ...)` chains
  extract_channel → {ingest_to_qdrant, ingest_to_neo4j concurrently} → invalidate_cache

`si()` = immutable signature (don't pass the previous task's result as
the first arg). When BOTH `include_qdrant` and `include_graph` are set,
Qdrant and Neo4j only depend on Phase 1's ES writes, not on each other,
so they're wrapped in a `group()` (implicit chord, `invalidate_cache`
as callback) to run concurrently instead of forming a needless barrier
— same rationale as `pipeline_task/service.py::dispatch_videos_pipeline`.
With only one of the two flags set, that single step runs plain
(a group of one buys nothing). `invalidate_cache` always runs last
(no-op if no ingestion happened upstream)."""

from __future__ import annotations
import domains.ycs.ingestion.source.extract.task
import domains.ycs.ingestion.ai.graph_extraction.task
import domains.ycs.ingestion.source.indexes.qdrant_index.tasks.task
import infra.celery

from typing import Any


logger = infra.celery.service.get_task_logger(__name__)


@infra.celery.service.app.task(
    bind=True,
    name="coelhonexus.ycs.ingestion.run_channel_pipeline",
)
def full_channel_pipeline(
    self,
    channel_id: str,
    max_results: int = 0,
    include_transcription: bool = True,
    include_qdrant: bool = True,
    include_graph: bool = False,
) -> dict[str, Any]:
    """Full pipeline: extract → {Qdrant, Neo4j concurrently} → clear cache.

    Each task runs in its own Celery worker (possibly on different queues).
    If any step fails, Celery retries that step — not the whole pipeline.

    This span covers only the (synchronous, near-instant) chain-build +
    dispatch — it does NOT wrap the actual pipeline work, which runs later
    in separate worker processes. Each dispatched step already opens its
    own `session(...)` under its own task id (see extract/qdrant_task/
    neo4j_task's task.py), so this span is a dispatcher-side record of
    "which steps were chosen for this run", not a parent of their traces."""
    with infra.opentelemetry.service.get_tracer().start_as_current_span(
        "coelhonexus.ycs.ingestion.pipeline.full_channel.dispatch",
        attributes={
            infra.langfuse.keys.KEEP: True,
            "coelhonexus.ycs.ingestion.channel_id": channel_id,
            "coelhonexus.ycs.ingestion.max_results": max_results,
            "coelhonexus.ycs.ingestion.include_qdrant": include_qdrant,
            "coelhonexus.ycs.ingestion.include_graph": include_graph,
        },
    ):
        ingest_steps = []
        if include_qdrant:
            ingest_steps.append(
                domains.ycs.ingestion.source.indexes.qdrant_index.tasks.task.ingest_to_qdrant.si()
            )
        if include_graph:
            ingest_steps.append(
                domains.ycs.ingestion.ai.graph_extraction.task.ingest_to_neo4j.si()
            )
        steps: list[Any] = [
            domains.ycs.ingestion.source.extract.task.extract_channel.si(
                channel_id, max_results, include_transcription
            ),
        ]
        if len(ingest_steps) > 1:
            steps.append(infra.celery.service.group(*ingest_steps))
        else:
            steps.extend(ingest_steps)
        steps.append(
            domains.ycs.ingestion.source.indexes.qdrant_index.tasks.task.invalidate_cache.si()
        )
        pipeline = infra.celery.service.chain(*steps)
        result = pipeline.apply_async()
    return {
        "pipeline_id": result.id,
        "steps": [
            (s.name if hasattr(s, "name") else "group(qdrant, neo4j)") for s in steps
        ],
        "channel_id": channel_id,
    }
