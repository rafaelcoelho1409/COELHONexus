"""Celery bridge for book extraction. Queued from POST /api/v1/bd/ingestion; progress flows back through the book's Valkey event
stream and the manifest in RustFS. Not re-exported from the package: importing it needs the Celery app (VALKEY_* and ENVIRONMENT)."""

from __future__ import annotations
import infra.celery
from . import params, runtime

import asyncio
import logging


logger = logging.getLogger(__name__)


@infra.celery.service.app.task(
    name=params.TASK_NAME,
    bind=True,
    acks_late=False,
    track_started=True,
    soft_time_limit=params.SOFT_TIME_LIMIT_S,
    time_limit=params.TIME_LIMIT_S,
)
def run_extraction(self, book_id: str, run_id: str, refresh: bool = False) -> dict:
    """Extract the pages of `book_id` into its active run's `raw/` prefix."""
    logger.info(
        f"[task] run_extraction book_id={book_id} run_id={run_id} refresh={refresh}"
    )
    try:

        @infra.langfuse.features.bd.trace_run(
            "extraction",
            book_id=book_id,
            run_id=run_id,
            session_id=run_id,
            metadata={"refresh": refresh},
            input_data={"refresh": refresh},
        )
        async def execute() -> dict:
            return await runtime.dispatch.service.run(book_id, run_id, refresh)

        return asyncio.run(execute())
    except (
        Exception
    ) as e:  # the task's result carries the failure; the worker must not crash on it
        logger.exception("[task] run_extraction failed")
        return runtime.dispatch.domain.result(
            book_id,
            run_id,
            "failed",
            0,
            runtime.dispatch.domain.error_text(e),
        )
