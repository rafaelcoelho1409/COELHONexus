"""Run-scoped context for schema-aware BD Query tools."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


QueryBackend = Literal["elasticsearch", "qdrant", "neo4j"]


@dataclass(slots = True)
class QuerySession:
    """Pin schema discovery and validation tools to the requested backend."""

    backend: QueryBackend
    schema: dict[str, Any] | None = None
    schema_fingerprint: str | None = None
    validated_query: str | None = None
    validation_valid: bool | None = None
    validation_error: str | None = None
