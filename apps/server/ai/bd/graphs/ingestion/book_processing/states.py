"""Typed state shared by Book Distiller ingestion graph nodes."""
from __future__ import annotations
from . import entities

from typing import TypedDict


class IngestionRunState(TypedDict, total = False):
    """Versioned book run state; large source and output text stays in RustFS."""

    book_id: str
    extraction_run_id: str
    agentic_run_id: str
    workflow_version: str
    replay_from_node: str
    replay_skip_nodes: list[str]
    source_manifest_key: str
    source_manifest_sha256: str
    run_created_at: float
    expected_page_count: int
    source_page_refs: list[entities.PageReference]
    page_refs: list[entities.IngestionPageReference]
    page_audits: list[entities.IngestionPageAuditResult]
    work_items: list[dict[str, object]]
    page_results: list[entities.IngestionPageResult]
    source_metadata: dict[str, object]
    book_metadata: dict[str, object]
    book_metadata_sha256: str
    quality_report: dict[str, object]
    quality_status: str
    content_selection: list[dict[str, object]]
    content_selection_key: str
    content_selection_sha256: str
    content_selection_revision: int
    selected_page_count: int
    excluded_page_count: int
    processed_book_candidate_key: str
    processed_book_key: str
    processed_book_sha256: str
    processed_book_revision: int
    processed_page_count: int
    contents_status: str
    visual_candidate_count: int
    visual_completed_count: int
    visual_converted_count: int
    visual_failed_count: int
    visual_failed_figures: list[dict[str, object]]
    status: str
