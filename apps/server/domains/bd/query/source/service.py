"""Coordinate BD Query access to retrieval stores and saved-query history."""

from __future__ import annotations
import infra
from . import domain, indexes, keys, params

import asyncio
from typing import Any


def namespaces() -> dict[str, Any]:
    return {
        "apps": [params.APP_BD],
        "backends": list(params.BACKENDS),
        "matrix": {
            params.APP_BD: {
                params.BACKEND_ELASTICSEARCH: {
                    "available": True,
                    "label": "BD · processed pages and passages",
                    "target": ",".join(params.ELASTICSEARCH_INDEX_NAMES),
                },
                params.BACKEND_QDRANT: {
                    "available": True,
                    "label": "BD · embedded page passages",
                    "target": params.QDRANT_COLLECTION_PREFIX,
                },
                params.BACKEND_NEO4J: {
                    "available": True,
                    "label": "BD · books, sections, and concepts",
                    "target": "(:COELHONexus:BD)",
                },
            },
        },
    }


async def run_raw_query(backend: str, body_text: str) -> dict[str, Any]:
    if backend not in params.BACKENDS:
        return domain.raw_response(
            backend,
            ok=False,
            error=f"Unsupported backend: {backend}.",
        )
    if len(body_text) > params.MAX_QUERY_BODY_CHARS:
        return domain.raw_response(
            backend,
            ok=False,
            error=f"Query body exceeds {params.MAX_QUERY_BODY_CHARS} characters.",
        )
    try:
        async with asyncio.timeout(params.QUERY_EXECUTION_TIMEOUT_S):
            schema = await query_schema(backend)
            valid, error = await validate_query(backend, body_text, schema=schema)
            if not valid:
                return domain.bound_raw_response(
                    domain.raw_response(
                        backend,
                        ok=False,
                        error=error or "Query failed backend validation.",
                    )
                )
            if backend == params.BACKEND_ELASTICSEARCH:
                response = await indexes.elasticsearch_index.service.run_raw_query(
                    body_text
                )
            elif backend == params.BACKEND_QDRANT:
                response = await indexes.qdrant_index.service.run_raw_query(body_text)
            else:
                response = await indexes.neo4j_index.service.run_raw_query(body_text)
            return domain.bound_raw_response(response)
    except TimeoutError:
        return domain.raw_response(
            backend,
            ok=False,
            error=f"Query validation and execution exceeded {params.QUERY_EXECUTION_TIMEOUT_S:g} seconds.",
        )


async def query_schema(backend: str) -> dict[str, Any]:
    if backend == params.BACKEND_ELASTICSEARCH:
        return await indexes.elasticsearch_index.service.query_schema()
    if backend == params.BACKEND_QDRANT:
        return await indexes.qdrant_index.service.query_schema()
    if backend == params.BACKEND_NEO4J:
        return await indexes.neo4j_index.service.query_schema()
    return {}


async def validate_query(
    backend: str,
    body_text: str,
    *,
    schema: dict[str, Any],
) -> tuple[bool, str | None]:
    """Validate a generated query against the selected store and live schema."""
    if backend == params.BACKEND_ELASTICSEARCH:
        return await indexes.elasticsearch_index.service.validate_query(body_text)
    if backend == params.BACKEND_QDRANT:
        return await indexes.qdrant_index.service.validate_query(
            body_text, schema=schema
        )
    if backend == params.BACKEND_NEO4J:
        return await indexes.neo4j_index.service.validate_query(body_text)
    return False, f"Unsupported backend: {backend}."


async def list_query_history(
    pg_url: str,
    *,
    backend: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Read recent BD Query history from Postgres."""
    await _ensure_query_history_table(pg_url)
    with infra.postgres.service.span(
        "select",
        **{"db.collection.name": keys.HISTORY_TABLE_NAME},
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
                f"SELECT id, backend, body, prompt, favorite, created_at "
                f"FROM {keys.HISTORY_TABLE_NAME}{where} "
                "ORDER BY created_at DESC LIMIT %s",
                tuple(values),
            )
            rows = await result.fetchall()
    return [
        {
            "id": int(row[0]),
            "backend": row[1],
            "app": params.APP_BD,
            "body": row[2],
            "prompt": row[3] or "",
            "favorite": bool(row[4]),
            "created_at": row[5].isoformat() if row[5] is not None else "",
        }
        for row in rows
    ]


async def save_query_history(
    pg_url: str,
    *,
    backend: str,
    body: str,
    prompt: str,
) -> int:
    """Save one BD Query history entry in Postgres."""
    await _ensure_query_history_table(pg_url)
    with infra.postgres.service.span(
        "insert",
        **{"db.collection.name": keys.HISTORY_TABLE_NAME},
    ):
        async with await infra.postgres.service.connect(pg_url) as connection:
            result = await connection.execute(
                f"INSERT INTO {keys.HISTORY_TABLE_NAME} "
                "(backend, body, prompt, favorite) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (backend, body, prompt, False),
            )
            row = await result.fetchone()
            await connection.commit()
    return int(row[0]) if row else 0


async def delete_query_history(pg_url: str, entry_id: int) -> int:
    """Delete one BD Query history entry from Postgres."""
    await _ensure_query_history_table(pg_url)
    with infra.postgres.service.span(
        "delete",
        **{"db.collection.name": keys.HISTORY_TABLE_NAME},
    ):
        async with await infra.postgres.service.connect(pg_url) as connection:
            result = await connection.execute(
                f"DELETE FROM {keys.HISTORY_TABLE_NAME} WHERE id = %s",
                (entry_id,),
            )
            await connection.commit()
    return int(getattr(result, "rowcount", 0) or 0)


async def _ensure_query_history_table(pg_url: str) -> None:
    """Create the BD Query history table and its indexes when first needed."""
    with infra.postgres.service.span(
        "bootstrap",
        **{"db.collection.name": keys.HISTORY_TABLE_NAME},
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
                    owner        TEXT,
                    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
                )
            """)
            await connection.execute(f"""
                CREATE INDEX IF NOT EXISTS bd_query_history_created_idx
                    ON {keys.HISTORY_TABLE_NAME} (created_at DESC)
            """)
            await connection.execute(f"""
                CREATE INDEX IF NOT EXISTS bd_query_history_backend_idx
                    ON {keys.HISTORY_TABLE_NAME} (backend, created_at DESC)
            """)
