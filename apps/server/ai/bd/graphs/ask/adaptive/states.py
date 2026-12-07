"""Transient, book-scoped state for one adaptive BD Ask run."""
from __future__ import annotations

from typing import TypedDict


class AdaptiveAskState(TypedDict, total = False):
    question: str
    thread_id: str
    turn_id: str
    conversation_history: list[dict]
    force_mode: str
    supplied_sub_questions: list[str]
    intent: str
    mode: str
    use_external_search: bool
    external_search_query: str
    external_search_status: str
    external_search_provider: str
    external_search_error: str
    external_documents: list[dict]
    web_search_result: dict
    research_plan: str
    planning_error_type: str
    neo4j_intent: dict
    sub_questions: list[str]
    queries: list[str]
    retrieval_queries: list[str]
    documents: list[dict]
    retrieved_evidence: list[dict]
    graded_evidence: list[dict]
    document_count: int
    retrieval_sources: list[str]
    retrieval_source_status: dict[str, dict[str, str]]
    retrieval_diagnostics: dict
    retrieval_sufficient: bool
    retrieval_coverage: str
    grading_reasoning: str
    retrieval_followup_queries: list[str]
    grading_error_type: str
    grading_diagnostics: dict
    retrieval_error: str
    retry_count: int
    generation: str
    generation_claims: list[dict]
    generation_error_type: str
    generation_abstention_reason: str
    generation_recovery_attempted: bool
    citations: list[dict]
    evidence_ids: list[str]
    grounded: bool
    confidence_score: float
    verification_status: str
    verification_error_type: str
    verification_reasoning: str
    verification_diagnostics: dict
    sub_results: list[dict]
    sub_answers: list[dict]
