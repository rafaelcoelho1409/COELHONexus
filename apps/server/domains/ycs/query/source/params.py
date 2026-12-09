"""ycs/query — limits, app/backend identifiers, app→namespace map.

Per docs/CODE-CONVENTIONS.md §2 — loose scalars + identifier constants
live here, not in `service.py` (where the I/O orchestration lives).

The `APP_BACKENDS` map is the single source of truth for which (app,
backend) pairs are queryable."""

from __future__ import annotations
import infra.elasticsearch
from ... import ingestion
from . import entities

# Default result-set sizing for query requests that omit a size or limit.
DEFAULT_LIMIT: int = 20

# Per-hit text snippet cap. The raw `Document.text` / transcript `content`
# fields can be tens of kilobytes; we truncate at projection time so the
# JSON response stays bounded.
SNIPPET_CHARS: int = 600


# Identifier strings — kept here, not as inlined literals scattered
# through schemas / service / router. Rename in one place → propagates.
APP_YCS: str = "ycs"

BACKEND_ES: str = "elasticsearch"
BACKEND_QDRANT: str = "qdrant"
BACKEND_NEO4J: str = "neo4j"

APPS: tuple[str, ...] = (APP_YCS,)
BACKENDS: tuple[str, ...] = (BACKEND_ES, BACKEND_QDRANT, BACKEND_NEO4J)


# Source of truth — the app x backend matrix. Service + router
# both read from here so adding another app later is a one-line change.
APP_BACKENDS: dict[str, dict[str, entities.AppNamespace]] = {
    APP_YCS: {
        BACKEND_ES: entities.AppNamespace(
            available=True,
            label="YCS · metadata + transcripts",
            target=f"{infra.elasticsearch.keys.INDEX_METADATA},{infra.elasticsearch.keys.INDEX_TRANSCRIPTIONS}",
        ),
        BACKEND_QDRANT: entities.AppNamespace(
            available=True,
            label="YCS · transcript chunks",
            target=ingestion.source.indexes.qdrant_index.params.QDRANT_COLLECTION,
        ),
        BACKEND_NEO4J: entities.AppNamespace(
            available=True,
            label="YCS · entities + videos",
            target="__Entity__,Document,Video,Channel",
        ),
    },
}


# Raw-DSL read-only safety guard tunables (`domain.py`'s
# assert_cypher_readonly / parse_es_body / parse_qdrant_body).

# Match a write-keyword as a WHOLE TOKEN (word boundaries) outside of
# string literals. Matched in lowercase against a literal-stripped copy
# of the query so a sneaky `"CREATE ..."` inside a string property doesn't
# graph-projection procedures that mutate state.
CYPHER_WRITE_KEYWORDS: tuple[str, ...] = (
    "create",
    "merge",
    "delete",
    "set",
    "remove",
    "drop",
    "load",
    "foreach",
    "detach",
)
NEO4J_SCOPE_LABEL: str = ingestion.source.indexes.neo4j_index.params.SOURCE_LABEL

ES_DEFAULT_SIZE = 20
QDRANT_DEFAULT_LIMIT = 20
ES_MAX_SIZE = 200
QDRANT_MAX_LIMIT = 200
QDRANT_VIDEO_SEARCH_OVERFETCH = 4
MAX_QDRANT_QUERY_TEXT_CHARS = 4_000
NEO4J_MAX_LIMIT = 100
NEO4J_RAW_SUMMARY_FIELDS = 3
MAX_ES_OFFSET = 10_000
MAX_RAW_RESULT_HITS = 200
MAX_HISTORY_ERROR_CHARS = 240
MAX_HISTORY_DURATION_MS = 86_400_000
HISTORY_MERGE_WINDOW_S = 60
QDRANT_READ_OPS: tuple[str, ...] = ("search", "scroll", "query_points", "count")

# Qdrant payload field shape — must match `domains.ycs.ingestion.source.indexes.qdrant_index.domain
# .build_payload`. Keep this list in sync if the writer changes.
QDRANT_EXPECTED_PAYLOAD_KEYS = (
    "content",
    "video_id",
    "chunk_index",
    "total_chunks",
    "title",
    "channel",
    "channel_id",
    "lang",
    "upload_date",
    "webpage_url",
    "content_hash",
)


# Schema-cache TTL — declared floor is static, live overlay refreshes cheaply.
SCHEMA_TTL_S = 300
