"""State contract for YCS Ask's parallel retrieval subgraph."""
from __future__ import annotations

from typing import TypedDict

from langchain_core.documents import Document


class RetrievalState(TypedDict, total = False):
    question: str
    thread_id: str
    route: str
    mode: str
    search_query: str
    queries: list[str]
    retrieval_queries: list[str]
    channel_ids: list[str]
    use_external_search: bool
    external_search_query: str
    external_search_status: str
    external_search_context: str
    external_search_citations: list[dict]
    documents: list[Document]
    pre_grade_documents: list[Document]
    sub_questions: list[str]
    sub_results: list[dict]
    retrieval_sources: list[str]
    retrieval_statuses: dict[str, str]
    skipped_arms: list[str]
    arm_empty_streaks: dict[str, int]
    elasticsearch_results: dict
    qdrant_results: dict
    neo4j_results: dict
    web_search_result: dict
