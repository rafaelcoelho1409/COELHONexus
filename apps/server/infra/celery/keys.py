"""celery keys — broker routing namespace: queue names + task paths + routes.

These are Celery routing KEYS (`task_default_queue`, `task_routes`
keys, `app.conf.include` entries) — the strings the broker, the
workers (`-Q` flags via `Values.celery.queues`), and the routers must
agree on. Queue names stay env-scoped via `domain.scoped_queue` (see
its docstring for the Helm-mirror contract).
"""

from __future__ import annotations
from . import domain, params


Q_DEFAULT = domain.scoped_queue("coelhonexus-default", params.ENVIRONMENT)
Q_YCS = domain.scoped_queue("coelhonexus-ycs", params.ENVIRONMENT)
Q_BD = domain.scoped_queue("coelhonexus-bd", params.ENVIRONMENT)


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


# Route stable task-name namespaces to their product queues.
TASK_ROUTES = {
    "coelhonexus.bd.*": {"queue": Q_BD},
    "coelhonexus.ycs.*": {"queue": Q_YCS},
}
