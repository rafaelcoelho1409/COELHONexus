"""Read-only schema and validation tools for BD Query drafting."""

from __future__ import annotations
import domains
from . import entities

import json
from typing import Annotated

from langchain.tools import ToolRuntime, tool
from pydantic import Field


@tool
async def bd_query_get_schema(
    backend: entities.QueryBackend,
    runtime: ToolRuntime[entities.QuerySession],
) -> str:
    """Read the current schema for the backend selected for this query draft.

    The schema includes Elasticsearch mappings, Qdrant collection/vector/payload
    details, or the typed Neo4j graph contract and observed values. Live details
    are reported when available, with declared schema fallback otherwise.
    """
    if backend != runtime.context.backend:
        raise ValueError(
            "The schema tool backend must match the backend selected for this draft."
        )
    source = domains.bd.query.source
    schema = await source.service.query_schema(runtime.context.backend)
    runtime.context.schema = schema
    runtime.context.schema_fingerprint = source.domain.schema_fingerprint(schema)
    runtime.context.validated_query = None
    runtime.context.validation_valid = None
    runtime.context.validation_error = None
    return json.dumps(
        {
            "backend": runtime.context.backend,
            "live_schema_available": bool(schema.get("live_schema_available")),
            "live_data_available": bool(schema.get("live_data_available")),
            "schema_fingerprint": runtime.context.schema_fingerprint,
            "schema": schema,
        },
        ensure_ascii=False,
        default=str,
    )


@tool
async def bd_query_validate(
    backend: entities.QueryBackend,
    query: Annotated[str, Field(min_length=1, max_length=100_000)],
    runtime: ToolRuntime[entities.QuerySession],
) -> str:
    """Validate a candidate against BD's read-only policy and selected store schema.

    This checks the query without executing it. The backend is fixed to the
    one selected for this draft.
    """
    if backend != runtime.context.backend:
        raise ValueError(
            "The validation tool backend must match the backend selected for this draft."
        )
    source = domains.bd.query.source
    schema = runtime.context.schema
    if schema is None:
        schema = await source.service.query_schema(runtime.context.backend)
        runtime.context.schema = schema
        runtime.context.schema_fingerprint = source.domain.schema_fingerprint(schema)
    valid, error = await source.service.validate_query(
        runtime.context.backend,
        query,
        schema=schema,
    )
    runtime.context.validated_query = query
    runtime.context.validation_valid = valid
    runtime.context.validation_error = error
    return json.dumps(
        {
            "backend": runtime.context.backend,
            "valid": valid,
            "validation_error": error,
            "schema_fingerprint": runtime.context.schema_fingerprint,
        },
        ensure_ascii=False,
        default=str,
    )
