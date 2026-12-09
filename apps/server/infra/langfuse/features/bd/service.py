"""BD run tracing and generation metadata layered on the shared OTel setup."""

from __future__ import annotations

import contextlib
import functools
import inspect
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextvars import Token
from typing import Any

import infra
from ... import service as langfuse_service
from . import domain


def trace_node(feature: str, stage: str, node_name: str, node: Callable) -> Callable:
    """Wrap a top-level BD LangGraph node with the shared workflow-node span."""
    if callable(getattr(node, "ainvoke", None)):
        subgraph = node

        async def invoke_subgraph(state, config=None, **kwargs):
            return await subgraph.ainvoke(state, config=config, **kwargs)

        node = invoke_subgraph
    traced = infra.opentelemetry.service.node_tracer(
        prefix=f"coelhonexus.bd.{feature}",
        workflow=f"coelhonexus.bd.{feature}",
        stage=stage,
        span_prefix=f"coelhonexus.bd.{feature}.node",
        state_attrs=domain.state_attributes,
    )
    return traced(node_name)(node)


def _resolve(value: Any, args: tuple, kwargs: dict) -> Any:
    return value(args, kwargs) if callable(value) else value


def _score_result(feature: str, summary: dict[str, Any]) -> None:
    status = summary.get("status")
    failed = (
        status in {"failed", "cancelled", "rejected", "lease_lost"}
        or summary.get("ok") is False
    )
    infra.langfuse.service.record_score(
        f"coelhonexus.bd.{feature}.score.run_success",
        0.0 if failed else 1.0,
        comment=f"feature={feature}; status={status or 'completed'}",
    )
    if feature == "ask":
        confidence = summary.get("confidence_score")
        if type(confidence) in (int, float) and 0 <= confidence <= 1:
            infra.langfuse.service.record_score(
                "coelhonexus.bd.ask.score.confidence",
                float(confidence),
            )
        if type(summary.get("citation_count")) is int:
            infra.langfuse.service.record_score(
                "coelhonexus.bd.ask.score.citation_count",
                float(summary["citation_count"]),
            )
        verification = summary.get("verification_status")
        if verification in {"verified", "unverified"}:
            infra.langfuse.service.record_score(
                "coelhonexus.bd.ask.score.verified",
                1.0 if verification == "verified" else 0.0,
            )
    elif feature == "query" and type(summary.get("valid")) is bool:
        infra.langfuse.service.record_score(
            "coelhonexus.bd.query.score.valid",
            float(summary["valid"]),
        )
    elif feature == "ingestion":
        quality = summary.get("quality_report")
        if isinstance(quality, dict):
            pages_total = quality.get("pages_total")
            pages_completed = quality.get("pages_completed")
            if (
                type(pages_total) is int
                and pages_total > 0
                and type(pages_completed) is int
            ):
                infra.langfuse.service.record_score(
                    "coelhonexus.bd.ingestion.score.page_completion_rate",
                    min(1.0, max(0.0, pages_completed / pages_total)),
                )
            visual_total = quality.get("visual_figures_considered")
            visual_failed = quality.get("visual_figures_failed")
            if (
                type(visual_total) is int
                and visual_total > 0
                and type(visual_failed) is int
            ):
                infra.langfuse.service.record_score(
                    "coelhonexus.bd.ingestion.score.visual_failure_rate",
                    min(1.0, max(0.0, visual_failed / visual_total)),
                )
            if quality.get("contents_status") in {"complete", "incomplete"}:
                infra.langfuse.service.record_score(
                    "coelhonexus.bd.ingestion.score.contents_complete",
                    float(quality["contents_status"] == "complete"),
                )
            verified = quality.get("patches_source_verified")
            unconfirmed = quality.get("patches_source_unconfirmed")
            if (
                type(verified) is int
                and type(unconfirmed) is int
                and verified + unconfirmed > 0
            ):
                infra.langfuse.service.record_score(
                    "coelhonexus.bd.ingestion.score.source_verification_rate",
                    verified / (verified + unconfirmed),
                )
            fallback_count = quality.get("structured_output_fallback_count")
            if (
                type(fallback_count) is int
                and type(pages_total) is int
                and pages_total > 0
            ):
                infra.langfuse.service.record_score(
                    "coelhonexus.bd.ingestion.score.structured_output_fallback_rate",
                    min(1.0, max(0.0, fallback_count / pages_total)),
                )
            metadata_review = quality.get("book_metadata_review_required")
            if type(metadata_review) is bool:
                infra.langfuse.service.record_score(
                    "coelhonexus.bd.ingestion.score.metadata_review_required",
                    float(metadata_review),
                )
    elif feature == "distill":
        quality = summary.get("structural_quality")
        if isinstance(quality, dict):
            coverage = quality.get("page_coverage_rate")
            if type(coverage) in (int, float) and 0 <= coverage <= 1:
                infra.langfuse.service.record_score(
                    "coelhonexus.bd.distill.score.page_coverage", float(coverage)
                )
            for key, score_name in (
                (
                    "citation_integrity_passed",
                    "coelhonexus.bd.distill.score.citation_integrity",
                ),
                (
                    "quote_support_passed",
                    "coelhonexus.bd.distill.score.quote_support",
                ),
            ):
                if type(quality.get(key)) is bool:
                    infra.langfuse.service.record_score(score_name, float(quality[key]))
            for numerator_key, denominator_key, score_name in (
                (
                    "valid_source_reference_count",
                    "source_reference_count",
                    "coelhonexus.bd.distill.score.valid_source_reference_rate",
                ),
                (
                    "supported_evidence_quote_count",
                    "evidence_quote_count",
                    "coelhonexus.bd.distill.score.supported_quote_rate",
                ),
            ):
                numerator, denominator = (
                    quality.get(numerator_key),
                    quality.get(denominator_key),
                )
                if (
                    type(numerator) is int
                    and type(denominator) is int
                    and denominator > 0
                ):
                    infra.langfuse.service.record_score(
                        score_name,
                        min(1.0, max(0.0, numerator / denominator)),
                    )


@contextlib.contextmanager
def _trace_scope(
    feature: str,
    *,
    book_id: str | None,
    run_id: str | None,
    session_id: str | None,
    metadata: Mapping[str, Any] | None,
    input_data: Mapping[str, Any] | None,
) -> Iterator[None]:
    session = session_id or run_id or uuid.uuid4().hex
    prompt_token: Token = langfuse_service._prompt_reference.set(None)
    skills_token: Token = langfuse_service._available_skills.set({})
    loaded_prompts_token: Token = langfuse_service._loaded_prompts.set(
        dict(langfuse_service._loaded_prompts.get() or {})
    )
    loaded_skills_token: Token = langfuse_service._loaded_skills.set(
        dict(langfuse_service._loaded_skills.get() or {})
    )
    try:
        workflow_name = f"coelhonexus.bd.{feature}"
        with infra.langfuse.service.session(workflow_name, session):
            span = infra.opentelemetry.service.get_current_span()
            if span is not None and getattr(span, "is_recording", lambda: False)():
                span.set_attribute(infra.langfuse.keys.KEEP, True)
                span.set_attribute(infra.langfuse.keys.KIND, "agent")
                span.set_attribute(infra.langfuse.keys.OBSERVATION_TYPE, "agent")
                span.set_attribute(infra.langfuse.keys.TRACE_NAME, workflow_name)
                span.set_attribute(infra.langfuse.keys.OBS_META_WORKFLOW, workflow_name)
            trace_metadata = {"app": "bd", "feature": feature}
            if book_id:
                trace_metadata["book_id"] = book_id
            if run_id:
                trace_metadata["run_id"] = run_id
            if metadata:
                trace_metadata.update(metadata)
            infra.langfuse.service.set_current_span_langfuse_trace_metadata(
                trace_metadata
            )
            infra.langfuse.service.set_current_span_langfuse_observation_metadata(
                {"app": "bd", "feature": feature},
            )
            if input_data:
                infra.langfuse.service.set_current_span_langfuse_io(
                    input_data=dict(input_data)
                )
            yield
    finally:
        langfuse_service._prompt_reference.reset(prompt_token)
        langfuse_service._available_skills.reset(skills_token)
        langfuse_service._loaded_prompts.reset(loaded_prompts_token)
        langfuse_service._loaded_skills.reset(loaded_skills_token)


def _finish(
    feature: str, summary: dict[str, Any], error: BaseException | None = None
) -> None:
    output = dict(summary)
    if error is not None:
        output = {"status": "error", "error_type": type(error).__name__}
    asset_metadata = {
        f"{name}.version": version
        for name, version in sorted(
            (langfuse_service._loaded_prompts.get() or {}).items()
        )
    }
    asset_metadata.update(
        {
            f"{name}.version": version
            for name, version in sorted(
                (langfuse_service._loaded_skills.get() or {}).items()
            )
        }
    )
    infra.langfuse.service.set_current_span_langfuse_trace_metadata(asset_metadata)
    infra.langfuse.service.set_current_span_langfuse_io(output_data=output)
    _score_result(feature, output)


def _record_run_metrics(
    feature: str,
    summary: dict[str, Any],
    started_at: float,
    error: BaseException | None = None,
) -> None:
    failed = error is not None or (
        summary.get("status")
        in {"failed", "cancelled", "rejected", "lease_lost", "error"}
        or summary.get("ok") is False
    )
    infra.opentelemetry.service.record_bd_workflow_run(
        feature=feature,
        outcome="error" if failed else "ok",
        duration_s=time.perf_counter() - started_at,
    )


def trace_run(
    feature: str,
    *,
    book_id: Any = None,
    run_id: Any = None,
    session_id: Any = None,
    metadata: Any = None,
    input_data: Any = None,
) -> Callable:
    """Trace one BD coroutine or async stream with safe IDs and outcome scores."""

    def decorate(fn: Callable) -> Callable:
        if inspect.isasyncgenfunction(fn):

            @functools.wraps(fn)
            async def stream_wrapper(*args, **kwargs):
                started_at = time.perf_counter()
                resolved = {
                    "book_id": _resolve(book_id, args, kwargs),
                    "run_id": _resolve(run_id, args, kwargs),
                    "session_id": _resolve(session_id, args, kwargs),
                    "metadata": _resolve(metadata, args, kwargs),
                    "input_data": _resolve(input_data, args, kwargs),
                }
                summary: dict[str, Any] = {"status": "completed"}
                with _trace_scope(feature, **resolved):
                    try:
                        async for item in fn(*args, **kwargs):
                            if isinstance(item, dict):
                                event = item.get("event")
                                if event == "error":
                                    summary = {"status": "failed"}
                                elif event in {"result", "done"}:
                                    payload = item.get("data")
                                    if isinstance(payload, dict):
                                        summary = domain.summary(payload)
                                elif "data" in item and isinstance(item["data"], dict):
                                    summary = domain.summary(item["data"])
                            yield item
                    except BaseException as error:
                        _finish(feature, summary, error)
                        _record_run_metrics(feature, summary, started_at, error)
                        raise
                    else:
                        _finish(feature, summary)
                        _record_run_metrics(feature, summary, started_at)

            return stream_wrapper

        @functools.wraps(fn)
        async def async_wrapper(*args, **kwargs):
            started_at = time.perf_counter()
            resolved = {
                "book_id": _resolve(book_id, args, kwargs),
                "run_id": _resolve(run_id, args, kwargs),
                "session_id": _resolve(session_id, args, kwargs),
                "metadata": _resolve(metadata, args, kwargs),
                "input_data": _resolve(input_data, args, kwargs),
            }
            with _trace_scope(feature, **resolved):
                try:
                    result = await fn(*args, **kwargs)
                except BaseException as error:
                    _finish(feature, {}, error)
                    _record_run_metrics(feature, {}, started_at, error)
                    raise
                summary = domain.summary(result)
                _finish(feature, summary)
                _record_run_metrics(feature, summary, started_at)
                return result

        return async_wrapper

    return decorate
