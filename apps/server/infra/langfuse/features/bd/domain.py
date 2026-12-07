"""Pure projection of BD workflow state and results for Langfuse traces."""

from __future__ import annotations

from typing import Any


def state_attributes(state: dict) -> dict[str, Any]:
    """Keep only compact identifiers and progress fields on workflow spans."""
    allowed = (
        "book_id",
        "run_id",
        "agentic_run_id",
        "extraction_run_id",
        "backend",
        "status",
        "page_count",
        "expected_page_count",
        "completed_pages",
    )
    return {
        key: value[:120] if isinstance(value, str) else value
        for key in allowed
        if (value := state.get(key)) is not None
        and isinstance(value, (str, int, float, bool))
    }


def summary(value: Any) -> dict[str, Any]:
    """Keep trace I/O useful without attaching questions, book content, or answers."""
    fields = (
        "status",
        "ok",
        "valid",
        "attempts",
        "duration_ms",
        "took_ms",
        "total",
        "expected_page_count",
        "completed_pages",
        "confidence_score",
        "verification_status",
        "structural_quality",
    )
    if not isinstance(value, dict):
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="python")
        else:
            value = {key: getattr(value, key) for key in fields if hasattr(value, key)}
    if not isinstance(value, dict):
        return {"status": "completed"}

    output: dict[str, Any] = {}
    for key in fields:
        item = value.get(key)
        if item is None or isinstance(item, (str, int, float, bool)):
            if item is not None:
                output[key] = item[:120] if isinstance(item, str) else item
        elif key == "structural_quality" and isinstance(item, dict):
            output[key] = {
                metric: score
                for metric, score in item.items()
                if isinstance(metric, str) and type(score) in (int, float, bool)
            }
    citations = value.get("citations")
    if isinstance(citations, list):
        output["citation_count"] = len(citations)
    quality_report = value.get("quality_report")
    if isinstance(quality_report, dict):
        quality_fields = (
            "status",
            "pages_total",
            "pages_completed",
            "visual_figures_considered",
            "visual_figures_failed",
            "contents_status",
            "audit_warning_count",
            "unresolved_issue_count",
            "structured_output_fallback_count",
            "deterministic_only_audit_pages",
            "patches_source_verified",
            "patches_source_unconfirmed",
            "book_metadata_review_required",
        )
        output["quality_report"] = {
            key: quality_report[key]
            for key in quality_fields
            if type(quality_report.get(key)) in (str, int, float, bool)
        }
    return output or {"status": "completed"}
