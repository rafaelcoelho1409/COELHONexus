"""Celery app instance + worker_process_init signal handler.

The only module that imports the `celery` library: everything the rest of
the code needs from it is reached dotted through here — `app` (task
decorators), `chain` / `group` (canvas), `get_task_logger`, `AsyncResult`,
`get_result(task_id)` and `revoke(task_id, ...)`.

Per-worker init provisions the RustFS bucket + warms the endpoint
credential store. Both steps are best-effort — failures degrade
gracefully (env-key fallback / first-task bucket 404) without blocking
worker boot.

The log-record bootstrap below mirrors `main.py`'s on purpose instead
of importing it: the worker cannot import the FastAPI app (it would
pull the whole web lifespan into every fork).
"""

from __future__ import annotations
import domains, infra

import ast
import asyncio
import logging
import sys

# Celery prefork children don't inherit sys.path modifications from the
# parent, so ensure /app is on path before any task imports.
if "/app" not in sys.path:
    sys.path.insert(0, "/app")

_LOG_FORMAT = (
    "%(asctime)s %(levelname)s %(name)s "
    "[trace_id=%(otelTraceID)s span_id=%(otelSpanID)s] %(message)s"
)


def _install_log_record_defaults() -> None:
    old_factory = logging.getLogRecordFactory()
    if getattr(old_factory, "_coelho_otel_defaults", False):
        return

    def record_factory(*args, **kwargs):
        record = old_factory(*args, **kwargs)
        record.otelTraceID = getattr(record, "otelTraceID", "0")
        record.otelSpanID = getattr(record, "otelSpanID", "0")
        return record

    record_factory._coelho_otel_defaults = True  # type: ignore[attr-defined]
    logging.setLogRecordFactory(record_factory)


_install_log_record_defaults()
logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT)


from . import keys, params

from celery import Celery, chain, group
from celery.result import AsyncResult
from celery.signals import worker_process_init, worker_process_shutdown
from celery.utils.log import get_task_logger


logger = logging.getLogger(__name__)


app = Celery("coelhonexus")

_celery_config = {
    "broker_url": params.VALKEY_URL,
    "result_backend": params.VALKEY_URL,
    "task_serializer": "json",
    "result_serializer": "json",
    "accept_content": ["json"],
    "result_expires": params.RESULT_EXPIRES_S,
    "task_track_started": True,
    "task_default_queue": keys.Q_DEFAULT,
    "task_routes": keys.TASK_ROUTES,
    "worker_prefetch_multiplier": params.WORKER_PREFETCH_MULTIPLIER,
    "broker_connection_retry_on_startup": True,
    # Flower events — required or Flower's task list stays empty.
    "worker_send_task_events": True,
    "task_send_sent_event": True,
    "event_queue_expires": params.EVENT_QUEUE_EXPIRES_S,
    "timezone": "UTC",
}
if params.VALKEY_SSL_OPTIONS is not None:
    _celery_config["broker_use_ssl"] = params.VALKEY_SSL_OPTIONS
    _celery_config["redis_backend_use_ssl"] = params.VALKEY_SSL_OPTIONS

app.config_from_object(_celery_config)

app.conf.include = keys.TASK_INCLUDE


def get_result(task_id: str) -> AsyncResult:
    """Result handle for a task id on this app's broker / result backend."""
    return AsyncResult(task_id, app=app)


def revoke(task_id: str, **kwargs) -> None:
    """Revoke a task; pass `terminate=True, signal="SIGTERM"` to kill a running one."""
    app.control.revoke(task_id, **kwargs)


def inspect_task_by_args(task_name: str, task_args: tuple[str, ...]) -> str | None:
    """Return active, reserved, or absent when worker inspection is complete; None means unknown."""
    try:
        inspector = app.control.inspect(timeout=2.0)
        workers = inspector.ping()
        if not workers:
            return None
        active = inspector.active()
        reserved = inspector.reserved()
    except Exception as error:
        logger.warning(
            "[celery] task inspection failed (%s: %s)", type(error).__name__, error
        )
        return None
    if active is None or reserved is None:
        return None
    worker_names = set(workers)
    if not worker_names.issubset(active) or not worker_names.issubset(reserved):
        return None

    for worker_tasks, state in ((active, "active"), (reserved, "reserved")):
        for tasks in worker_tasks.values():
            for task in tasks:
                if task.get("name") != task_name:
                    continue
                args = task.get("args")
                if isinstance(args, str):
                    try:
                        args = ast.literal_eval(args)
                    except (SyntaxError, ValueError):
                        continue
                if isinstance(args, (list, tuple)) and tuple(args) == task_args:
                    return state
    return "absent"


@worker_process_init.connect(weak=False)
def _worker_process_init(**_kwargs) -> None:
    # OTel MUST run first: each fork needs its own provider (parent SDK state doesn't survive fork()).
    try:
        infra.opentelemetry.service.init_otel_for_celery_worker()
    except Exception as e:
        logger.warning(
            f"[worker-init] OTel init failed "
            f"({type(e).__name__}: {e}); spans will be no-ops, no LangFuse/"
            f"Tempo data from this worker"
        )
    try:
        asyncio.run(infra.rustfs.service.get_storage().ensure_bucket())
    except Exception as e:
        logger.warning(
            f"[worker-init] RustFS ensure_bucket failed "
            f"({type(e).__name__}: {e}); ingestion tasks will fail until "
            f"RustFS is reachable + creds are correct"
        )
    try:
        domains.settings.credentials.service.warm()
    except Exception as e:
        logger.warning(
            f"[worker-init] LLM credential store warm failed "
            f"({type(e).__name__}: {e}); endpoint clients will use env keys only"
        )


@worker_process_shutdown.connect(weak=False)
def _worker_process_shutdown(**_kwargs) -> None:
    try:
        infra.opentelemetry.service.shutdown_otel()
    except Exception as error:
        logger.warning(
            "[worker-shutdown] OTel shutdown failed (%s)", type(error).__name__
        )


# Public surface for the rest of the code (the re-exports are intentional).
__all__ = [
    "AsyncResult",
    "app",
    "chain",
    "get_result",
    "get_task_logger",
    "group",
    "revoke",
]
