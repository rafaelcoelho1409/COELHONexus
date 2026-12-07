"""celery keys — broker routing namespace: queue names + task paths + routes.

These are Celery routing KEYS (`task_default_queue`, `task_routes`
keys, `app.conf.include` entries) — the strings the broker, the
workers (`-Q` flags via `Values.celery.queues`), and the routers must
agree on. Queue names stay env-scoped via `domain.scoped_queue` (see
its docstring for the Helm-mirror contract).
"""
from __future__ import annotations
from . import domain, params


Q_DEFAULT = domain.scoped_queue("default", params.ENVIRONMENT)
Q_CRAWLER = domain.scoped_queue("crawler", params.ENVIRONMENT)
Q_YCS = domain.scoped_queue("ycs", params.ENVIRONMENT)
Q_BD = domain.scoped_queue("bd", params.ENVIRONMENT)


# Task modules are imported from their owning AI and source packages.
TASK_INCLUDE = [
    "domains.bd.ingestion.source.task",
    "domains.bd.ingestion.ai.task",
    "domains.bd.ingestion.ai.retrieval_index.task",
    "domains.bd.ingestion.ai.retrieval_index.migration.task",
    "domains.bd.distill.ai.task",
    "domains.ycs.ingestion.ai.task",
    "domains.ycs.ingestion.source.extract.task",
    "domains.ycs.ingestion.source.indexes.qdrant_index.tasks.task",
    "domains.ycs.ingestion.ai.graph_extraction.task",
    "domains.ycs.ingestion.source.runtime.pipeline.task",
    "domains.ycs.ingestion.source.indexes.qdrant_index.migration.task",
]


# per-module queue isolation: BD and YCS work each have an independent queue
TASK_ROUTES = {
    # Route legacy IDs while workers import the task modules from their current AI package.
    "domains.bd.ingestion.task.*": {"queue": Q_BD},
    "domains.bd.ingestion.ai.task.*": {"queue": Q_BD},
    "domains.bd.ingestion.retrieval_index.task.*": {"queue": Q_BD},
    "domains.bd.ingestion.retrieval_index.migration.*": {"queue": Q_BD},
    # The indexing task retains its registered ID for queued deliveries and manifests.
    "domains.bd.ingestion.ai.retrieval_index.task.*": {"queue": Q_BD},
    "domains.bd.distill.task.*": {"queue": Q_BD},
    "domains.ycs.*": {"queue": Q_YCS},
}
