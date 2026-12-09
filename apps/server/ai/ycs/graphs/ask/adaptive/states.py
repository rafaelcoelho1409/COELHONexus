"""Transient state for one YCS adaptive Ask run."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict


class AdaptiveAskState(TypedDict, total=False):
    question: str
    thread_id: str
    turn_id: str
    route: str
    contextualized: bool
    intent: str
    mode: str
    force_mode: str
    generation: str
    generation_claims: list[dict]
    generation_error_type: str
    generation_abstention_reason: str
    generation_recovery_attempted: bool
    generation_used_pre_grade_candidates: bool
    # JSON-safe document projections; raw LangChain Documents stay in retrieval.
    documents: list[dict]
    document_count: int
    pre_grade_documents: list[dict]
    citations: list[dict]
    evidence_ids: list[str]
    grounded: bool
    confidence_score: float
    verification_status: str
    verification_reasoning: str
    verification_error_type: str
    grading_error_type: str
    grading_diagnostics: dict
    grading_reasoning: str
    retrieval_coverage: str
    retrieval_sufficient: bool
    retrieval_followup_queries: list[str]
    retrieval_sources: list[str]
    retrieval_statuses: dict[str, str]
    elasticsearch_results: dict
    qdrant_results: dict
    neo4j_results: dict
    web_search_result: dict
    use_external_search: bool
    retry_count: int
    search_query: str
    queries: list[str]
    retrieval_queries: list[str]
    conversation_history: list[dict]
    channel_ids: list[str]
    skipped_arms: list[str]
    arm_empty_streaks: dict[str, int]
    sub_questions: list[str]
    sub_results: Annotated[list[dict], operator.add]
    research_plan: str
    external_search_status: str
    external_search_query: str
    external_search_context: str
    external_search_citations: list[dict]
