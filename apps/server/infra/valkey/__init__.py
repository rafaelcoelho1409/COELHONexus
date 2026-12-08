"""infra/valkey — Valkey connection config + client factories.

Every domain, entrypoint and the Celery broker config reach Valkey through
here. The `redis-py` client remains the RESP-compatible client library used
by both Valkey and Celery. Domains keep owning what they store (key names,
channels, TTLs)."""

from . import domain, params, service


__all__ = ["domain", "params", "service"]
