"""Quality reporting and manifest-last publication for an agentic ingestion run."""

from __future__ import annotations
import domains
from ....... import agents, graphs

import asyncio
import hashlib
import inspect
import json
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any


ArtifactWriter = Callable[[str, str, str], Any]
PageReader = Callable[[str], str | None | Awaitable[str | None]]


async def verify_pages(
    state: graphs.ingestion.book_processing.states.IngestionRunState,
    read_page: PageReader,
    progress_callback: graphs.service.ProgressReporter | None = None,
) -> dict[str, object]:
    """Re-read every delivered page's source and output and check them against each other, outside any agent."""
    source_keys = {ref["page"]: ref["source_key"] for ref in state["page_refs"]}
    publication = domains.bd.ingestion.ai.publication
    semaphore = asyncio.Semaphore(publication.params.VERIFY_CONCURRENCY)

    async def read(key: str) -> str:
        text = read_page(key)
        if inspect.isawaitable(text):
            text = await text
        if not isinstance(text, str):
            raise TypeError(f"{key} could not be read as Markdown text")
        return text

    delivered = [
        page
        for page in state["page_results"]
        if page.get("delivery_disposition", "include") != "discarded_blank"
    ]
    total = len(delivered)
    completed = 0
    active = 0
    progress_lock = asyncio.Lock()

    async def update_progress(*, active_delta: int, completed_delta: int = 0) -> None:
        nonlocal active, completed
        async with progress_lock:
            next_active = active + active_delta
            next_completed = completed + completed_delta
            await graphs.service.report_node_page_progress(
                progress_callback,
                "publish",
                next_completed,
                total,
                next_active,
            )
            active = next_active
            completed = next_completed

    if progress_callback is not None and total > 0:
        await graphs.service.report_node_page_progress(
            progress_callback, "publish", 0, total, 0
        )

    async def check(page: dict[str, Any]) -> tuple[int, bool, int]:
        content_key = page.get("enriched_key") or page["normalized_key"]
        content_sha256 = page.get("enriched_sha256") or page["normalized_sha256"]
        async with semaphore:
            started = False
            succeeded = False
            try:
                await update_progress(active_delta=1)
                started = True
                source, normalized = await asyncio.gather(
                    read(source_keys[page["page"]]),
                    read(content_key),
                )
                result = (
                    page["page"],
                    publication.domain.sha256_matches(normalized, content_sha256),
                    publication.domain.lost_alphanumeric(source, normalized),
                )
                succeeded = True
                return result
            finally:
                if started:
                    await update_progress(
                        active_delta=-1,
                        completed_delta=1 if succeeded else 0,
                    )

    rows = await asyncio.gather(*(check(page) for page in delivered))
    return domains.bd.ingestion.ai.publication.domain.summarize(
        len(rows),
        [number for number, intact, _ in rows if not intact],
        {number: lost for number, _, lost in rows if lost},
    )


async def publish(
    state: graphs.ingestion.book_processing.states.IngestionRunState,
    write_artifact: ArtifactWriter,
    read_page: PageReader | None = None,
    progress_callback: graphs.service.ProgressReporter | None = None,
) -> dict:
    """Write the quality report and the completed run manifest as the final object write."""
    page_results = state.get("page_results")
    expected_page_count = state.get("expected_page_count")
    if not isinstance(page_results, list) or len(page_results) != expected_page_count:
        raise ValueError("cannot publish an incomplete page result set")
    if [page.get("page") for page in page_results] != list(
        range(1, expected_page_count + 1)
    ):
        raise ValueError("page results must cover every physical page in order")
    if any(
        page.get("status") not in {"done", "review_required"} for page in page_results
    ):
        raise ValueError("cannot publish a page with a failed or pending status")
    if not state.get("book_metadata_sha256"):
        raise ValueError("book metadata must be persisted before run publication")
    selection = state.get("content_selection")
    if not isinstance(selection, list) or len(selection) != expected_page_count:
        raise ValueError(
            "a complete content selection must be persisted before run publication"
        )
    if not state.get("content_selection_key") or not state.get(
        "content_selection_sha256"
    ):
        raise ValueError("content selection must be persisted before run publication")
    if not state.get("processed_book_key") or not state.get("processed_book_sha256"):
        raise ValueError(
            "the processed-book manifest must be persisted before run publication"
        )

    verification = (
        await verify_pages(state, read_page, progress_callback)
        if read_page is not None
        else None
    )
    if verification is not None and verification["integrity_failure_pages"]:
        raise ValueError(
            f"pages {verification['integrity_failure_pages']} do not match the hash recorded when they were written"
        )

    assessments = [
        agents.schemas.PageAssessment.model_validate(page["assessment"])
        for page in page_results
    ]
    issue_counts = Counter(
        issue.code.value for assessment in assessments for issue in assessment.issues
    )
    page_kinds = Counter(assessment.page_kind.value for assessment in assessments)
    review_pages = [
        page["page"] for page in page_results if page["status"] == "review_required"
    ]
    unverified_pages = [
        page["page"]
        for page in state["page_audits"]
        if page.get("structured_output_fallback") is True
        or page.get("audit_mode") == "deterministic_limit"
    ]
    unverified_page_set = set(unverified_pages)
    unverified_audit_details = [
        {
            "page_number": page["page"],
            "audit_mode": page.get("audit_mode", "unknown"),
            "reason": (page.get("warnings") or [None])[0],
        }
        for page in state["page_audits"]
        if page.get("page") in unverified_page_set
    ]
    delivered_page_numbers = [
        page["page"]
        for page in page_results
        if page.get("delivery_disposition", "include") != "discarded_blank"
    ]
    discarded_blank_pages = [
        page["page"]
        for page in page_results
        if page.get("delivery_disposition") == "discarded_blank"
    ]
    visual_failed_figures = state.get("visual_failed_figures")
    if not isinstance(visual_failed_figures, list) or not visual_failed_figures:
        visual_failed_figures = [
            {
                "page_number": page["page"],
                "figure_name": figure["figure_name"],
                "failure_type": figure.get("failure_type", "unknown"),
            }
            for page in page_results
            for figure in page.get("visual_failed_figures", [])
        ]
    visual_failed_pages = sorted(
        {figure["page_number"] for figure in visual_failed_figures}
    )
    visual_failed_count = max(
        state.get("visual_failed_count", 0), len(visual_failed_figures)
    )
    audit_fallback_pages = [
        page["page"]
        for page in state["page_audits"]
        if page.get("structured_output_fallback") is True
    ]
    audit_warning_count = sum(
        len(page.get("warnings", [])) for page in state["page_audits"]
    )
    content_selection_review_pages = [
        page["page_number"]
        for page in selection
        if page.get("decision_source") == "conservative_fallback"
    ]
    repair_context_chars = sum(
        page.get("repair_context_chars", 0) for page in page_results
    )
    markdown_chars_by_page = {
        page["page"]: page["markdown_chars"] for page in state["page_audits"]
    }
    unbounded_repair_context_chars = sum(
        markdown_chars_by_page.get(page["page"], 0) * page.get("repair_call_count", 0)
        for page in page_results
    )
    # Audit warnings are informational; unresolved page, metadata, visual, or source checks keep the run under review.
    quality_status = (
        "complete_with_review"
        if (
            review_pages
            or unverified_pages
            or state["book_metadata"].get("review_required")
            or (verification is not None and verification["text_loss_pages"])
            or content_selection_review_pages
            or visual_failed_count
            or state.get("contents_status") != "complete"
        )
        else "complete"
    )
    review_reasons = Counter()
    mechanical_fixes = Counter()
    source_verification_statuses = Counter(
        result.get("status", "unknown")
        for page in page_results
        for result in page.get("source_verification_results", [])
    )
    for page in page_results:
        mechanical_fixes.update(page.get("mechanical_fix_counts", {}))
        if page["status"] != "review_required":
            continue
        if page["review_required_issue_ids"]:
            review_reasons["unresolved_issues"] += 1
        if page.get("error"):
            review_reasons["repair_errors"] += 1
    if content_selection_review_pages:
        review_reasons["content_selection_fallback"] += len(
            content_selection_review_pages
        )
    if unverified_pages:
        review_reasons["audit_unverified"] += len(unverified_pages)
    if state["book_metadata"].get("review_required"):
        review_reasons["book_metadata"] += 1
    if verification is not None and verification["text_loss_pages"]:
        review_reasons["source_text_loss"] += len(verification["text_loss_pages"])
    if state.get("contents_status") != "complete":
        review_reasons["contents_reconciliation"] += 1
    if visual_failed_count:
        review_reasons["visual_extraction_failure"] += visual_failed_count
    content_selection_review_details = [
        {
            "page_number": page["page_number"],
            "classification_error": page.get("classification_error"),
            "classifier_provider": page.get("classifier_provider"),
            "classifier_model": page.get("classifier_model"),
            "classifier_response_shape": page.get("classifier_response_shape"),
        }
        for page in selection
        if page.get("decision_source") == "conservative_fallback"
    ]
    quality_report = {
        "book_id": state["book_id"],
        "extraction_run_id": state["extraction_run_id"],
        "agentic_run_id": state["agentic_run_id"],
        "workflow_version": state["workflow_version"],
        "pages_total": expected_page_count,
        "pages_completed": len(page_results),
        "delivered_page_numbers": delivered_page_numbers,
        "delivered_page_count": len(delivered_page_numbers),
        "distill_selected_page_count": state.get("selected_page_count", 0),
        "distill_excluded_page_count": state.get("excluded_page_count", 0),
        "distill_excluded_pages": [
            page["page_number"]
            for page in selection
            if page.get("disposition") == "exclude"
        ],
        "pages_skipped_for_content_selection": [
            page["page"] for page in page_results if page.get("repair_skipped_reason")
        ],
        "pages_skipped_for_content_selection_count": sum(
            bool(page.get("repair_skipped_reason")) for page in page_results
        ),
        "processed_page_count": state.get("processed_page_count", 0),
        "processed_book_revision": state.get("processed_book_revision"),
        "contents_status": state.get("contents_status"),
        "visual_figures_considered": state.get("visual_candidate_count", 0),
        "visual_figures_completed": state.get("visual_completed_count", 0),
        "visual_figures_converted": state.get("visual_converted_count", 0),
        "visual_figures_failed": visual_failed_count,
        "visual_failed_pages": visual_failed_pages,
        "visual_failed_figures": visual_failed_figures,
        "visual_figures_retained": max(
            0,
            state.get("visual_completed_count", 0)
            - state.get("visual_converted_count", 0)
            - visual_failed_count,
        ),
        "content_selection_review_pages": content_selection_review_pages,
        "content_selection_review_count": len(content_selection_review_pages),
        "content_selection_review_details": content_selection_review_details,
        "discarded_blank_pages": discarded_blank_pages,
        "discarded_blank_page_count": len(discarded_blank_pages),
        "pages_requiring_review": review_pages,
        "unverified_pages": unverified_pages,
        "unverified_page_count": len(unverified_pages),
        "unverified_audit_details": unverified_audit_details,
        "review_reasons": dict(sorted(review_reasons.items())),
        "mechanical_fixes": dict(sorted(mechanical_fixes.items())),
        "pages_with_audit_warnings": [
            page["page"] for page in state["page_audits"] if page.get("warnings")
        ],
        "audit_warning_count": audit_warning_count,
        "structured_output_fallback_pages": audit_fallback_pages,
        "structured_output_fallback_count": len(audit_fallback_pages),
        "deterministic_only_audit_pages": [
            page["page"]
            for page in state["page_audits"]
            if page.get("audit_mode") == "deterministic_only"
        ],
        "page_kinds": dict(sorted(page_kinds.items())),
        "blank_pages": [
            assessment.page_number
            for assessment in assessments
            if assessment.page_kind.value == "blank"
        ],
        "image_only_pages": [
            assessment.page_number
            for assessment in assessments
            if assessment.page_kind.value == "image_only"
        ],
        "issues_by_code": dict(sorted(issue_counts.items())),
        "proposals_total": sum(page["patch_proposal_count"] for page in page_results),
        "patches_auto_applied": sum(
            len(page["auto_applied_issue_ids"]) for page in page_results
        ),
        "patches_source_verified": sum(
            len(page.get("source_verified_issue_ids", [])) for page in page_results
        ),
        "patches_source_unconfirmed": sum(
            count
            for status, count in source_verification_statuses.items()
            if status != "confirmed"
        ),
        "source_verification_statuses": dict(
            sorted(source_verification_statuses.items())
        ),
        "source_verification_unavailable_count": sum(
            page.get("source_verification_unavailable_count", 0)
            for page in page_results
        ),
        "unresolved_issue_count": sum(
            len(page["review_required_issue_ids"]) for page in page_results
        ),
        "repair_context_chars": repair_context_chars,
        "estimated_unbounded_repair_context_chars": unbounded_repair_context_chars,
        "estimated_repair_context_chars_saved": max(
            0, unbounded_repair_context_chars - repair_context_chars
        ),
        "media_pages": [
            page["page"]
            for page in page_results
            if page["assessment"].get("page_kind") in {"mixed", "image_only"}
        ],
        "book_metadata_review_required": state["book_metadata"].get(
            "review_required", True
        ),
        "verification": verification,
        "status": quality_status,
    }
    report_content = _json(quality_report)
    report_sha256 = hashlib.sha256(report_content.encode("utf-8")).hexdigest()
    report_key = domains.bd.ingestion.source.storage.keys.agentic_quality_report_key(
        state["book_id"],
        state["agentic_run_id"],
    )
    await _write(write_artifact, report_key, report_content, "application/json")

    page_artifacts = [
        domains.bd.ingestion.ai.runs.schemas.IngestionPageArtifact(
            page_number=page["page"],
            source_key=next(
                ref["source_key"]
                for ref in state["page_refs"]
                if ref["page"] == page["page"]
            ),
            source_sha256=page["source_sha256"],
            normalized_key=page["normalized_key"],
            enriched_key=page.get("enriched_key"),
            assessment_key=page["assessment_key"],
            patch_proposals_key=page["patch_proposals_key"],
            normalized_sha256=page["normalized_sha256"],
            enriched_sha256=page.get("enriched_sha256"),
            visual_artifacts_key=page.get("visual_artifacts_key"),
            visual_artifacts_sha256=page.get("visual_artifacts_sha256"),
            converted_figures=page.get("converted_figures", []),
            assessment_sha256=page["assessment_sha256"],
            patch_proposals_sha256=page["patch_proposals_sha256"],
            status=domains.bd.ingestion.ai.runs.schemas.AgenticPageStatus(
                page["status"]
            ),
            delivery_disposition=page.get("delivery_disposition", "include"),
        )
        for page in page_results
    ]
    finished_at = time.time()
    manifest = domains.bd.ingestion.ai.runs.schemas.IngestionAIRunManifest(
        workflow_version=state["workflow_version"],
        agentic_run_id=state["agentic_run_id"],
        book_id=state["book_id"],
        extraction_run_id=state["extraction_run_id"],
        source_manifest_key=state["source_manifest_key"],
        source_manifest_sha256=state["source_manifest_sha256"],
        status=domains.bd.ingestion.ai.runs.schemas.AgenticRunStatus.DONE,
        expected_page_count=expected_page_count,
        pages=page_artifacts,
        book_metadata_key=domains.bd.ingestion.source.storage.keys.agentic_book_metadata_key(
            state["book_id"],
            state["agentic_run_id"],
        ),
        book_metadata_sha256=state["book_metadata_sha256"],
        quality_report_key=report_key,
        quality_report_sha256=report_sha256,
        quality_status=quality_status,
        quality_review_reasons=dict(sorted(review_reasons.items())),
        content_selection_key=state["content_selection_key"],
        content_selection_sha256=state["content_selection_sha256"],
        content_selection_revision=state["content_selection_revision"],
        selected_page_count=state["selected_page_count"],
        excluded_page_count=state["excluded_page_count"],
        processed_book_key=state["processed_book_key"],
        processed_book_sha256=state["processed_book_sha256"],
        processed_book_revision=state["processed_book_revision"],
        processed_page_count=state["processed_page_count"],
        contents_status=state["contents_status"],
        delivered_page_count=len(delivered_page_numbers),
        discarded_blank_page_count=len(discarded_blank_pages),
        review_page_count=len(review_pages),
        unverified_page_count=len(unverified_pages),
        unverified_pages=unverified_pages,
        visual_failed_count=visual_failed_count,
        visual_failed_pages=visual_failed_pages,
        created_at=state["run_created_at"],
        updated_at=finished_at,
        finished_at=finished_at,
    )
    manifest_content = _json(manifest.model_dump(mode="json"))
    manifest_key = domains.bd.ingestion.source.storage.keys.agentic_manifest_key(
        state["book_id"],
        state["agentic_run_id"],
    )
    await _write(write_artifact, manifest_key, manifest_content, "application/json")
    return {
        "quality_report": quality_report,
        "status": "complete",
        "quality_status": quality_status,
    }


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


async def _write(
    writer: ArtifactWriter, key: str, content: str, content_type: str
) -> None:
    result = writer(key, content, content_type)
    if inspect.isawaitable(result):
        await result
