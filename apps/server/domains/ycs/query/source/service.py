"""Coordinate read-only YCS queries, schema access, and saved-query history."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from typing import Any

from fastapi import Request

import infra, domains
from . import domain, indexes, keys, params


logger = logging.getLogger(__name__)
_LOCAL_SCHEMA_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


@contextmanager
def query_span(operation: str, *, backend: str, app: str):
    """Attach one root trace/session to a direct YCS Query operation."""
    session_id = f"coelhonexus.ycs.query.{backend}.{uuid.uuid4().hex[:12]}"
    with (
        infra.langfuse.service.session(
            "coelhonexus.ycs.query",
            session_id=session_id,
            user_id=app or "default",
        ),
        infra.opentelemetry.service.get_tracer().start_as_current_span(
            f"coelhonexus.ycs.query.{operation}",
            attributes={
                infra.langfuse.keys.KEEP: True,
                infra.langfuse.keys.KIND: "workflow_root",
                infra.langfuse.keys.TRACE_NAME: f"coelhonexus.ycs.query.{operation}",
                "coelhonexus.ycs.query.backend": backend,
                "coelhonexus.ycs.query.app": app or "",
                "coelhonexus.ycs.query.session_id": session_id,
                infra.langfuse.keys.OBS_META_WORKFLOW: "coelhonexus.ycs.query",
            },
        ) as span,
        domains.settings.observability.service.langfuse_asset_scope("ycs"),
    ):
        span_context = span.get_span_context()
        yield f"{span_context.trace_id:032x}" if span_context.is_valid else None


def namespaces() -> dict[str, Any]:
    """Return YCS's supported database targets for the Query workbench."""
    return {
        "apps": list(params.APPS),
        "backends": list(params.BACKENDS),
        "matrix": {
            app: {
                backend: {
                    "available": namespace.available,
                    "label": namespace.label,
                    "target": namespace.target,
                }
                for backend, namespace in backend_map.items()
            }
            for app, backend_map in params.APP_BACKENDS.items()
        },
    }


async def query_simple(
    backend: str,
    *,
    app: str,
    query: str,
    limit: int,
    offset: int,
    request: Request,
) -> dict[str, Any]:
    """Keep the legacy free-text YCS search endpoints working."""
    if backend == params.BACKEND_ES:
        with query_span("elasticsearch.simple", backend=backend, app=app):
            return await indexes.elasticsearch_index.service.query_simple(
                app=app,
                q=query,
                limit=limit,
                offset=offset,
                request=request,
            )
    if backend == params.BACKEND_QDRANT:
        with query_span("qdrant.simple", backend=backend, app=app):
            return await indexes.qdrant_index.service.query_simple(
                app=app,
                q=query,
                limit=limit,
                request=request,
            )
    if backend == params.BACKEND_NEO4J:
        with query_span("neo4j.simple", backend=backend, app=app):
            return await indexes.neo4j_index.service.query_simple(
                app=app,
                q=query,
                limit=limit,
                request=request,
            )
    raise ValueError(f"Unsupported YCS query backend: {backend}.")


async def run_raw_query(
    backend: str,
    *,
    app: str,
    body_text: str,
    request: Request | None = None,
) -> dict[str, Any]:
    """Validate against the current schema, then run one bounded read-only query."""
    operations = {
        params.BACKEND_ES: (
            "elasticsearch.raw",
            indexes.elasticsearch_index.service.run_raw_query,
        ),
        params.BACKEND_QDRANT: (
            "qdrant.raw",
            indexes.qdrant_index.service.run_raw_query,
        ),
        params.BACKEND_NEO4J: ("neo4j.raw", indexes.neo4j_index.service.run_raw_query),
    }
    target = operations.get(backend)
    if target is None:
        raise ValueError(f"Unsupported YCS query backend: {backend}.")

    operation, runner = target
    with query_span(operation, backend=backend, app=app) as trace_id:
        schema = await query_schema(backend, request=request)
        valid, error = await validate_query(backend, body_text, schema=schema)
        if not valid:
            result = domain.raw_disallowed_response(
                backend,
                app,
                error or "Query failed YCS schema validation.",
            )
        else:
            result = await runner(app=app, body_text=body_text, request=request)
    result["trace_id"] = trace_id
    return result


async def query_schema(
    backend: str,
    *,
    request: Request | None = None,
    refresh: bool = False,
) -> dict[str, Any]:
    """Return the cached live-plus-declared schema for one YCS store."""
    builders: dict[str, Callable[[], Awaitable[dict[str, Any]]]] = {
        params.BACKEND_ES: indexes.elasticsearch_index.service.query_schema,
        params.BACKEND_QDRANT: indexes.qdrant_index.service.query_schema,
        params.BACKEND_NEO4J: indexes.neo4j_index.service.query_schema,
    }
    builder = builders.get(backend)
    if builder is None:
        raise ValueError(f"Unsupported YCS query backend: {backend}.")
    return await _schema_cached(
        backend=backend, request=request, refresh=refresh, builder=builder
    )


async def validate_query(
    backend: str,
    body_text: str,
    *,
    schema: dict[str, Any],
) -> tuple[bool, str | None]:
    """Validate generated query syntax and store-specific schema references."""
    validators = {
        params.BACKEND_ES: indexes.elasticsearch_index.service.validate_query,
        params.BACKEND_QDRANT: indexes.qdrant_index.service.validate_query,
        params.BACKEND_NEO4J: indexes.neo4j_index.service.validate_query,
    }
    validator = validators.get(backend)
    if validator is None:
        return False, f"Unsupported YCS query backend: {backend}."
    if backend == params.BACKEND_QDRANT:
        valid, error = await validator(body_text, schema=schema)
    else:
        valid, error = await validator(body_text)
    if not valid:
        return valid, error
    error = result_limit_error(backend, body_text)
    return error is None, error


def result_limit_error(backend: str, query_text: str) -> str | None:
    """Enforce the same result and offset caps for HTTP, MCP, and drafts."""
    maximum = {
        params.BACKEND_ES: params.ES_MAX_SIZE,
        params.BACKEND_QDRANT: params.QDRANT_MAX_LIMIT,
        params.BACKEND_NEO4J: params.NEO4J_MAX_LIMIT,
    }.get(backend)
    if maximum is None:
        return f"Unsupported YCS query backend: {backend}."

    try:
        if backend == params.BACKEND_ES:
            parsed = domain.parse_es_body(query_text)
            requested = int(parsed.body["size"])
            raw_offset = parsed.body.get("from", 0)
            if isinstance(raw_offset, bool) or not isinstance(raw_offset, int):
                return "Elasticsearch `from` must be an integer."
            if raw_offset < 0:
                return "Elasticsearch `from` must be zero or greater."
            if raw_offset > params.MAX_ES_OFFSET:
                return f"Elasticsearch `from` offset exceeds the YCS maximum of {params.MAX_ES_OFFSET}."
        elif backend == params.BACKEND_QDRANT:
            parsed = domain.parse_qdrant_body(query_text)
            if parsed.op == "count":
                return None
            requested = int(parsed.body["limit"])
        else:
            stripped = domain.patterns.CYPHER_STRING.sub("", query_text)
            stripped = domain.patterns.CYPHER_LINE_COMMENT.sub("", stripped)
            stripped = domain.patterns.CYPHER_BLOCK_COMMENT.sub("", stripped)
            limits = domain.patterns.CYPHER_LIMIT_VALUE.findall(stripped)
            if not limits:
                return "Neo4j queries must include an explicit numeric LIMIT."
            requested = max(int(value) for value in limits)
    except Exception:
        return None  # The backend validator supplies syntax and safety errors.

    if requested > maximum:
        return (
            f"Requested result limit {requested} exceeds the YCS maximum of {maximum}."
        )
    return None


async def _schema_cached(
    *,
    backend: str,
    request: Request | None,
    refresh: bool,
    builder: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """Read-through Valkey cache for a backend schema snapshot."""
    if request is None and not refresh:
        cached = _LOCAL_SCHEMA_CACHE.get(backend)
        if cached is not None and time.monotonic() - cached[0] < params.SCHEMA_TTL_S:
            return cached[1]
    valkey_aio = (
        getattr(request.app.state, "valkey_aio", None) if request is not None else None
    )
    key = keys.SCHEMA_KEY.format(backend=backend)
    if valkey_aio is not None and not refresh:
        try:
            raw = await valkey_aio.get(key)
        except Exception:  # noqa: BLE001
            raw = None
        if raw:
            try:
                cached = json.loads(raw)
                if isinstance(cached, dict):
                    return cached
            except (TypeError, ValueError):
                pass

    result = await builder()
    result["cached_at"] = int(time.time())
    if request is None:
        _LOCAL_SCHEMA_CACHE[backend] = (time.monotonic(), result)
    elif valkey_aio is not None:
        try:
            await valkey_aio.set(key, json.dumps(result), ex=params.SCHEMA_TTL_S)
        except Exception as error:  # noqa: BLE001
            logger.warning(
                f"[ycs:query:schema] Valkey cache write failed: {type(error).__name__}"
            )
    return result


async def save_query_history_entry(
    pg_url: str,
    *,
    backend: str,
    body: str,
    prompt: str,
    favorite: bool = False,
    execution_summary: dict[str, Any] | None = None,
    trace_id: str | None = None,
    merge_recent: bool = False,
) -> int:
    """Save one query history row and return its id."""
    await _ensure_query_history_table(pg_url)
    with infra.postgres.service.query_span(
        operation="insert",
        table=keys.HISTORY_TABLE_NAME,
    ):
        async with await infra.postgres.service.connect(pg_url) as connection:
            if merge_recent:
                await connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))",
                    (backend, body),
                )
                recent = await connection.execute(
                    f"SELECT id FROM {keys.HISTORY_TABLE_NAME} "
                    "WHERE backend = %s AND body = %s "
                    "AND created_at >= now() - (%s * INTERVAL '1 second') "
                    "ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                    (backend, body, params.HISTORY_MERGE_WINDOW_S),
                )
                recent_row = await recent.fetchone()
                if recent_row:
                    result = await connection.execute(
                        f"UPDATE {keys.HISTORY_TABLE_NAME} "
                        "SET prompt = CASE WHEN %s = '' THEN prompt ELSE %s END, "
                        "favorite = favorite OR %s "
                        "WHERE id = %s RETURNING id",
                        (prompt, prompt, favorite, recent_row[0]),
                    )
                    row = await result.fetchone()
                    await connection.commit()
                    return int(row[0]) if row else int(recent_row[0])

            result = await connection.execute(
                f"INSERT INTO {keys.HISTORY_TABLE_NAME} "
                "(backend, body, prompt, favorite, execution_summary, trace_id) "
                "VALUES (%s, %s, %s, %s, %s::jsonb, %s) RETURNING id",
                (
                    backend,
                    body,
                    prompt,
                    favorite,
                    (
                        json.dumps(execution_summary)
                        if execution_summary is not None
                        else None
                    ),
                    trace_id,
                ),
            )
            row = await result.fetchone()
            await connection.commit()
    return int(row[0]) if row else 0


async def record_query_execution_entry(
    pg_url: str,
    *,
    backend: str,
    body: str,
    result: dict[str, Any],
) -> int:
    """Persist an execution without retaining any returned document content."""
    trace_id = result.get("trace_id")
    return await save_query_history_entry(
        pg_url,
        backend=backend,
        body=body,
        prompt="",
        execution_summary=domain.raw_execution_summary(result),
        trace_id=trace_id if isinstance(trace_id, str) else None,
    )


async def list_query_history_entries(
    pg_url: str,
    *,
    backend: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return recent YCS saved queries, optionally filtered by backend."""
    await _ensure_query_history_table(pg_url)
    with infra.postgres.service.query_span(
        operation="select",
        table=keys.HISTORY_TABLE_NAME,
    ):
        async with await infra.postgres.service.connect(pg_url) as connection:
            filters: list[str] = []
            values: list[Any] = []
            if backend:
                filters.append("backend = %s")
                values.append(backend)
            where = f" WHERE {' AND '.join(filters)}" if filters else ""
            values.append(limit)
            result = await connection.execute(
                f"SELECT id, backend, body, prompt, favorite, created_at, "
                "execution_summary, trace_id "
                f"FROM {keys.HISTORY_TABLE_NAME}{where} "
                "ORDER BY created_at DESC LIMIT %s",
                tuple(values),
            )
            rows = await result.fetchall()
    items: list[dict[str, Any]] = []
    for row in rows:
        execution_summary = row[6]
        if isinstance(execution_summary, str):
            try:
                execution_summary = json.loads(execution_summary)
            except (TypeError, ValueError):
                execution_summary = None
        items.append(
            {
                "id": int(row[0]),
                "backend": row[1],
                "app": params.APP_YCS,
                "body": row[2],
                "prompt": row[3] or "",
                "favorite": bool(row[4]),
                "created_at": row[5].isoformat() if row[5] is not None else "",
                "execution_summary": (
                    execution_summary if isinstance(execution_summary, dict) else None
                ),
                "trace_id": row[7],
            }
        )
    return items


async def delete_query_history_entry(
    pg_url: str,
    entry_id: int,
) -> int:
    """Delete one YCS Query history entry."""
    await _ensure_query_history_table(pg_url)
    with infra.postgres.service.query_span(
        operation="delete",
        table=keys.HISTORY_TABLE_NAME,
    ):
        async with await infra.postgres.service.connect(pg_url) as connection:
            result = await connection.execute(
                f"DELETE FROM {keys.HISTORY_TABLE_NAME} WHERE id = %s",
                (entry_id,),
            )
            await connection.commit()
    return int(getattr(result, "rowcount", 0) or 0)


async def _ensure_query_history_table(pg_url: str) -> None:
    """Create the YCS Query history table and indexes on first use."""
    with infra.postgres.service.query_span(
        operation="bootstrap",
        table=keys.HISTORY_TABLE_NAME,
    ):
        async with await infra.postgres.service.connect(
            pg_url, autocommit=True
        ) as connection:
            await connection.execute(f"""
                CREATE TABLE IF NOT EXISTS {keys.HISTORY_TABLE_NAME} (
                    id           BIGSERIAL PRIMARY KEY,
                    backend      TEXT      NOT NULL,
                    body         TEXT      NOT NULL,
                    prompt       TEXT      NOT NULL DEFAULT '',
                    favorite     BOOLEAN   NOT NULL DEFAULT FALSE,
                    execution_summary JSONB,
                    trace_id    TEXT,
                    owner        TEXT,
                    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
                )
            """)
            await connection.execute(
                f"ALTER TABLE {keys.HISTORY_TABLE_NAME} "
                "ADD COLUMN IF NOT EXISTS execution_summary JSONB"
            )
            await connection.execute(
                f"ALTER TABLE {keys.HISTORY_TABLE_NAME} "
                "ADD COLUMN IF NOT EXISTS trace_id TEXT"
            )
            await connection.execute(f"""
                CREATE INDEX IF NOT EXISTS ycs_query_history_created_idx
                    ON {keys.HISTORY_TABLE_NAME} (created_at DESC)
            """)
            await connection.execute(f"""
                CREATE INDEX IF NOT EXISTS ycs_query_history_backend_idx
                    ON {keys.HISTORY_TABLE_NAME} (backend, created_at DESC)
            """)
            await connection.execute(f"""
                CREATE INDEX IF NOT EXISTS ycs_query_history_trace_idx
                    ON {keys.HISTORY_TABLE_NAME} (trace_id)
                    WHERE trace_id IS NOT NULL
            """)
