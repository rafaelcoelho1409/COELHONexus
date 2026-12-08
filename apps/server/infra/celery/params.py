"""Celery tunables — Valkey URL, env-scoped queues, task discovery + routing.

Hard reads (no defaults): a worker without broker config must fail fast
at import, not boot deaf (`infra.valkey.service.url()` raises when
`VALKEY_URL` and `VALKEY_HOST` are unset). This is also why `celery/` stays out of
`infra/__init__.py`'s eager chain.
"""

from __future__ import annotations
import infra

import os


VALKEY_URL = infra.valkey.service.url()
VALKEY_SSL_OPTIONS = infra.valkey.service.tls_options()


# ENVIRONMENT-suffixed queues so dev/prod don't steal each other's tasks
# on the shared Valkey broker (see keys.py — the queue names themselves
# live there, scoped via domain.scoped_queue).
ENVIRONMENT = os.environ["ENVIRONMENT"].lower()


# App-config numerics (were inline in service.py's config dict).
RESULT_EXPIRES_S = 86400
WORKER_PREFETCH_MULTIPLIER = 1
EVENT_QUEUE_EXPIRES_S = 60.0
