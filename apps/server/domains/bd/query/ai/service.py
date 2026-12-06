"""Generate, validate, and repair read-only BD retrieval queries."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

import ai
import domains
import infra

from .. import source

logger = logging.getLogger(__name__)


async def generate_query_stream(
    *,
    backend: str,
    user_prompt: str,
    previous: str,
    usage_id: str | None = None,
) -> AsyncIterator[dict[str, str]]:
    try:
        async for event in _generate_query_events(
            backend=backend,
            user_prompt=user_prompt,
            previous=previous,
            usage_id=usage_id,
        ):
            if event["event"] == "result":
                result = event["data"]
                yield {"data": json.dumps({"event": "chunk", "data": result["query"]})}
                done: dict[str, Any] = {
                    "event": "done",
                    "ok": result["valid"],
                    "final": result["query"],
                    "error": result["validation_error"],
                }
                if usage_id:
                    done[
                        "usage"
                    ] = await domains.settings.llm_counter.service.read_counters(
                        "bd", usage_id
                    )
                yield {"data": json.dumps(done)}
            else:
                yield {"data": json.dumps(event)}
    except Exception as error:  # noqa: BLE001 - LLM/provider errors are sent to the SSE client.
        logger.warning(
            f"[bd:query:ai] generation failed: {type(error).__name__}: {error}"
        )
        failure: dict[str, Any] = {
            "event": "error",
            "error": f"{type(error).__name__}: {error}",
        }
        if usage_id:
            failure["usage"] = await domains.settings.llm_counter.service.read_counters(
                "bd", usage_id
            )
        yield {"data": json.dumps(failure)}


async def draft_query(
    *,
    backend: str,
    user_prompt: str,
    previous: str = "",
) -> dict[str, Any]:
    """Draft and validate one query using the same flow as the HTTP workbench."""
    async for event in _generate_query_events(
        backend=backend,
        user_prompt=user_prompt,
        previous=previous,
    ):
        if event["event"] == "result":
            return event["data"]
    raise RuntimeError("The BD Query drafter returned no result")


@infra.langfuse.bd.trace_run(
    "query",
    run_id=lambda args, kwargs: kwargs.get("usage_id") or uuid.uuid4().hex,
    session_id=lambda args, kwargs: kwargs.get("usage_id"),
    metadata=lambda args, kwargs: {"backend": kwargs.get("backend")},
    input_data=lambda args, kwargs: {
        "prompt_chars": len(kwargs.get("user_prompt") or ""),
        "previous_chars": len(kwargs.get("previous") or ""),
    },
)
async def _generate_query_events(
    *,
    backend: str,
    user_prompt: str,
    previous: str,
    usage_id: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    if backend not in source.params.BACKENDS:
        raise ValueError(f"Unsupported backend: {backend}.")
    session = ai.bd.tools.query.entities.QuerySession(backend=backend)
    response = await ai.bd.agents.query.drafting.service.generate_query(
        backend=backend,
        user_prompt=user_prompt,
        previous=previous,
        session=session,
        usage_id=usage_id,
    )
    schema = session.schema
    if schema is None:
        schema = await source.service.query_schema(backend)
    schema_fingerprint = source.domain.schema_fingerprint(schema)
    model_name = (getattr(response, "response_metadata", None) or {}).get("model_name")
    if model_name:
        yield {"event": "model", "data": str(model_name)}
    candidate = _response_text(backend, response)
    validation = _session_validation(session, candidate)
    if validation is None:
        validation = await source.service.validate_query(
            backend, candidate, schema=schema
        )
    valid, error = validation
    attempts = 1
    if not valid:
        yield {"event": "repair"}
        session = ai.bd.tools.query.entities.QuerySession(backend=backend)
        response = await ai.bd.agents.query.drafting.service.generate_query(
            backend=backend,
            user_prompt=user_prompt,
            previous=candidate or previous,
            session=session,
            repair_error=error,
            usage_id=usage_id,
        )
        schema = session.schema
        if schema is None:
            schema = await source.service.query_schema(backend)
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
        attempts = 2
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


def _session_validation(
    session: ai.bd.tools.query.entities.QuerySession,
    candidate: str,
) -> tuple[bool, str | None] | None:
    """Reuse tool validation only when the returned query exactly matches it."""
    if session.validated_query == candidate and isinstance(
        session.validation_valid, bool
    ):
        return session.validation_valid, session.validation_error
    return None


def _response_text(backend: str, response: Any) -> str:
    content = getattr(response, "content", response)
    if (
        backend == source.params.BACKEND_NEO4J
        and isinstance(content, dict)
        and isinstance(content.get("query"), str)
    ):
        return content["query"].strip()
    if isinstance(content, list):
        content = "\n".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    text = str(content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    if backend == source.params.BACKEND_NEO4J:
        text = source.domain.normalize_neo4j_query(text)
    return text
