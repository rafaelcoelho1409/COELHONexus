"""infra/elasticsearch — env reads + connection tunables.

Env vars are injected from the Helm chart's `commonEnvVars` template
(`k8s/helm/templates/_helpers.tpl`) — `ELASTICSEARCH_HOST` is the full
URL (scheme + host + port), `ELASTICSEARCH_USERNAME` defaults to
`elastic`, `ELASTICSEARCH_PASSWORD` is loaded from `coelhonexus-secret`.

Index names live in `keys.py` (shared across modules per the §2 trigger),
not here."""

from __future__ import annotations

import os


# Connection — `ELASTICSEARCH_HOST` is a full URL with scheme + port.
ES_HOST = os.environ.get(
    "ELASTICSEARCH_HOST",
    "https://elasticsearch-es-http.elasticsearch.svc.cluster.local:9200",
)
ES_USERNAME = os.environ.get("ELASTICSEARCH_USERNAME", "elastic")
ES_PASSWORD = os.environ.get("ELASTICSEARCH_PASSWORD", "") or None

# ECK uses a self-signed certificate. `ELASTICSEARCH_CA_CERTS` can point to a
# trusted CA bundle when one is provisioned into the application namespace.
ES_VERIFY_CERTS = os.environ.get("ELASTICSEARCH_VERIFY_CERTS", "false").lower() in (
    "1",
    "true",
    "yes",
)
ES_CA_CERTS = os.environ.get("ELASTICSEARCH_CA_CERTS") or None

# Async client request timeout.
TIMEOUT_S = 30.0
