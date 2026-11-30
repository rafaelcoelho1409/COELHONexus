"""Compact LangGraph state for resumable Book Distiller reports."""
from __future__ import annotations
import domains

from typing import Annotated, Any, TypedDict


class DistillRunState(TypedDict, total = False):
    book_id: str
    run_id: str
    extraction_run_id: str
    ingestion_ai_run_id: str
    source_manifest_key: str
    source_manifest_sha256: str
    ingestion_ai_manifest_key: str
    ingestion_ai_manifest_sha256: str
    content_selection_key: str
    content_selection_sha256: str
    content_selection_revision: int
    processed_book_key: str
    processed_book_sha256: str
    processed_book_revision: int
    processed_page_count: int
    expected_page_count: int
    selected_page_count: int
    run_created_at: float
    resume_from_node: str | None
    replay_target_node: str | None
    title: str
    source_chapters: list[dict[str, Any]]
    chapter_mapping_notes: list[str]
    source_pages: list[domains.bd.distill.ai.entities.SourcePage]
    unit_refs: list[domains.bd.distill.ai.entities.UnitRef]
    extracted_units: Annotated[
        list[domains.bd.distill.ai.entities.UnitRef],
        domains.bd.distill.ai.entities.merge_unique_unit_refs,
    ]
    completed_units: Annotated[
        list[domains.bd.distill.ai.entities.UnitRef],
        domains.bd.distill.ai.entities.merge_unique_unit_refs,
    ]
    unit_ref: domains.bd.distill.ai.entities.UnitRef
    unit_batch: list[domains.bd.distill.ai.entities.UnitRef]
    chapter_refs: list[domains.bd.distill.ai.entities.ChapterRef]
    chapter_retrieval_refs: list[domains.bd.distill.ai.entities.ChapterRetrievalRef]
    chapter_retrieval_ref: domains.bd.distill.ai.entities.ChapterRetrievalRef
    chapter_retrieval_results: Annotated[
        list[domains.bd.distill.ai.entities.ChapterRetrievalResult],
        domains.bd.distill.ai.entities.merge_unique_chapter_retrieval_results,
    ]
    chapter_retrieval_context: domains.bd.distill.ai.entities.ChapterRetrievalResult
    total_chapter_retrievals: int
    logical_chapters: list[domains.bd.distill.ai.entities.LogicalChapterRef]
    report_chapters: list[domains.bd.distill.ai.entities.LogicalChapterRef]
    synthesized_chapters: Annotated[
        list[domains.bd.distill.ai.entities.ChapterRef],
        domains.bd.distill.ai.entities.merge_unique_chapter_refs,
    ]
    reviewed_chapters: Annotated[
        list[domains.bd.distill.ai.entities.LogicalChapterRef],
        domains.bd.distill.ai.entities.merge_unique_logical_chapter_refs,
    ]
    completed_chapters: Annotated[
        list[domains.bd.distill.ai.entities.ChapterRef],
        domains.bd.distill.ai.entities.merge_unique_chapter_refs,
    ]
    chapter_ref: domains.bd.distill.ai.entities.ChapterRef
    chapter_batch: list[domains.bd.distill.ai.entities.ChapterRef]
    logical_chapter_batch: list[domains.bd.distill.ai.entities.LogicalChapterRef]
    book_synthesis_key: str
    query: str
    include_web: bool
    retrieval_sources_to_run: list[str]
    elasticsearch_result: dict[str, Any]
    qdrant_result: dict[str, Any]
    neo4j_result: dict[str, Any]
    web_search_result: dict[str, Any]
    evidence: list[dict[str, Any]]
    source_status: dict[str, str]
    source_queries: dict[str, list[str]]
    decision_brief_key: str
    research_context_key: str
    report_key: str
    report_sha256: str
    html_key: str
    html_sha256: str
    covered_page_count: int
    uncovered_pages: list[int]
    review_required: bool
    structural_quality: dict[str, Any]
