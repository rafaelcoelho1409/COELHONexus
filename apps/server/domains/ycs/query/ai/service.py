"""Generate, validate, and repair read-only queries for YCS retrieval stores."""

from __future__ import annotations
import ai, domains, infra
from .. import source

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import Request


logger = logging.getLogger(__name__)


async def generate_query_stream(
    *,
    backend: str,
    user_prompt: str,
    previous: str,
    request: Request | None = None,
    usage_id: str | None = None,
) -> AsyncIterator[dict[str, str]]:
    """Stream a schema-aware query draft and at most one validated repair."""
    yield {"data": json.dumps({"event": "start", "phase": "generate"})}
    with source.service.query_span("ai.generate", backend=backend, app="ycs"):
        infra.langfuse.service.set_current_span_langfuse_io(
            input_data={
                "backend": backend,
                "prompt_chars": len(user_prompt),
                "previous_query_chars": len(previous),
            }
        )
        try:
            async for event in _generate_query_events(
                backend=backend,
                user_prompt=user_prompt,
                previous=previous,
                request=request,
                usage_id=usage_id,
            ):
                if event["event"] == "result":
                    result = event["data"]
                    infra.langfuse.service.set_current_span_langfuse_io(
                        output_data={
                            "status": "done" if result["valid"] else "invalid",
                            "backend": backend,
                            "valid": bool(result["valid"]),
                            "attempts": int(result["attempts"]),
                            "query_chars": len(result["query"]),
                        }
                    )
                    yield {
                        "data": json.dumps({"event": "chunk", "data": result["query"]})
                    }
                    done: dict[str, Any] = {
                        "event": "done",
                        "ok": result["valid"],
                        "final": result["query"],
                        "error": result["validation_error"],
                        "attempts": result["attempts"],
                    }
                    if usage_id:
                        done[
                            "usage"
                        ] = await domains.settings.llm_counter.service.read_counters(
                            "ycs", usage_id
                        )
                    yield {"data": json.dumps(done)}
                else:
                    yield {"data": json.dumps(event)}
        except Exception as error:  # noqa: BLE001 - provider and store errors are reported to the SSE client.
            logger.warning(
                f"[ycs:query:ai] generation failed: {type(error).__name__}: {error}"
            )
            infra.langfuse.service.set_current_span_langfuse_io(
                output_data={
                    "status": "error",
                    "backend": backend,
                    "error_type": type(error).__name__,
                }
            )
            failure: dict[str, Any] = {
                "event": "error",
                "error": f"{type(error).__name__}: {error}",
            }
            if usage_id:
                failure[
                    "usage"
                ] = await domains.settings.llm_counter.service.read_counters(
                    "ycs", usage_id
                )
            yield {"data": json.dumps(failure)}


async def _generate_query_events(
    *,
    backend: str,
    user_prompt: str,
    previous: str,
    request: Request | None,
    usage_id: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    if backend not in source.params.BACKENDS:
        raise ValueError(f"Unsupported YCS Query backend: {backend}.")

    schema = await _read_schema(backend, request=request)
    session = _new_session(backend, schema)
    response = await ai.ycs.agents.query.service.generate_query(
        backend=backend,
        user_prompt=user_prompt,
        previous=previous,
        session=session,
        usage_id=usage_id,
    )
    schema = session.schema or schema
    schema_fingerprint = source.domain.schema_fingerprint(schema)
    model_name = (getattr(response, "response_metadata", None) or {}).get("model_name")
    if model_name:
        yield {"event": "model", "model": str(model_name)}

    candidate = _response_text(backend, response)
    validation = _session_validation(session, candidate)
    if validation is None:
        validation = await source.service.validate_query(
            backend, candidate, schema=schema
        )
    valid, error = validation
    attempts = 1

    if not valid:
        yield {"event": "repair", "error": error}
        attempts = 2
        schema = await _read_schema(backend, request=request)
        session = _new_session(backend, schema)
        response = await ai.ycs.agents.query.service.generate_query(
            backend=backend,
            user_prompt=user_prompt,
            previous=candidate or previous,
            session=session,
            repair_error=error,
            usage_id=usage_id,
        )
        schema = session.schema or schema
        schema_fingerprint = source.domain.schema_fingerprint(schema)
        model_name = (getattr(response, "response_metadata", None) or {}).get(
            "model_name"
        ) or model_name
        candidate = _response_text(backend, response)
        validation = _session_validation(session, candidate)
        if validation is None:
            validation = await source.service.validate_query(
                backend, candidate, schema=schema
            )
        valid, error = validation

    infra.langfuse.service.record_score(
        "coelhonexus.ycs.query.score.valid",
        float(valid),
        comment=f"backend={backend}; attempts={attempts}",
    )
    infra.langfuse.service.record_score(
        "coelhonexus.ycs.query.score.repair_attempted",
        float(attempts > 1),
        comment=f"backend={backend}",
    )
    yield {
        "event": "result",
        "data": {
            "backend": backend,
            "query": candidate,
            "valid": valid,
            "validation_error": error,
            "model": str(model_name) if model_name else None,
            "attempts": attempts,
            "schema_fingerprint": schema_fingerprint,
        },
    }


async def _read_schema(backend: str, *, request: Request | None) -> dict[str, Any]:
    schema = await source.service.query_schema(backend, request=request)
    return {key: value for key, value in schema.items() if key != "cached_at"}


def _new_session(
    backend: str, schema: dict[str, Any]
) -> ai.ycs.tools.query.entities.QuerySession:
    return ai.ycs.tools.query.entities.QuerySession(
        backend=backend,
        schema=schema,
        schema_fingerprint=source.domain.schema_fingerprint(schema),
    )


def _session_validation(
    session: ai.ycs.tools.query.entities.QuerySession,
    candidate: str,
) -> tuple[bool, str | None] | None:
    """Reuse tool validation only when the returned query exactly matches it."""
    if session.validated_query == candidate and isinstance(
        session.validation_valid, bool
    ):
        return session.validation_valid, session.validation_error
    return None


def _response_text(backend: str, response: Any) -> str:
    """Extract and normalize one store query from the DeepAgent response."""
    content = getattr(response, "content", response)
    if (
        backend == source.params.BACKEND_NEO4J
        and isinstance(content, dict)
        and isinstance(content.get("query"), str)
    ):
        content = content["query"]
    if isinstance(content, list):
        content = "\n".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return source.domain.post_clean(str(content or ""), backend=backend)
