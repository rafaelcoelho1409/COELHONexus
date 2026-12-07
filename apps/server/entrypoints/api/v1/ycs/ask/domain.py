"""Pure YCS Ask payload and state projections (no I/O)."""
from __future__ import annotations

from typing import Any


def serialize_update(node_name: str, update: dict[str, Any]) -> dict[str, Any]:
    """Project a LangGraph astream update patch into a JSON-safe dict for SSE. Documents are slugged; generations pass through."""
    result: dict[str, Any] = {"node": node_name}
    if "documents" in update:
        documents = update["documents"] or []
        result["documents"] = [
            {
                "video_id":        doc.metadata.get("video_id"),
                "title":           doc.metadata.get("title"),
                "source":          doc.metadata.get("source"),
                "content_preview": doc.page_content[:200],
            }
            for doc in documents
        ]
        result["document_count"] = len(documents)
    if "generation" in update:
        result["generation"] = update["generation"]
    # Without this, citations were dropped at serialisation and only appeared on page reload.
    if "citations" in update and update["citations"]:
        result["citations"] = update["citations"]
    if "search_query" in update:
        result["search_query"] = update["search_query"]
    if "retry_count" in update:
        result["retry_count"] = update["retry_count"]
    if "mode" in update:
        result["mode"] = update["mode"]
    if "intent" in update:
        result["intent"] = update["intent"]
    if "retrieval_sources" in update:
        result["retrieval_sources"] = update["retrieval_sources"] or []
    if "retrieval_statuses" in update:
        result["retrieval_statuses"] = update["retrieval_statuses"] or {}
    if "sub_questions" in update and update["sub_questions"]:
        result["sub_questions"] = update["sub_questions"]
    if "research_plan" in update and update["research_plan"]:
        result["research_plan"] = update["research_plan"]
    if "sub_results" in update and update["sub_results"]:
        # 2026-09-16: ship the FULL list (not just latest) so the
        # frontend flips every card even on a bulk `run_subagents`
        # return; `latest_*` stay for backward compat with older JS.
        result["sub_results"] = [
            {
                "sub_question": (item.get("sub_question", "") or ""),
                "answer":       (item.get("answer", "") or ""),
                "result_kind":  (item.get("result_kind", "answer") or "answer"),
                "error_kind":   (item.get("error_kind", "") or ""),
                "grounded":     bool(item.get("grounded", False)),
                "citations":    item.get("citations", []) or [],
                "retrieval_sources": item.get("retrieval_sources", []) or [],
            }
            for item in update["sub_results"]
            if isinstance(item, dict)
        ]
        latest = update["sub_results"][-1]
        result["latest_sub_question"] = latest.get("sub_question", "")
        result["latest_sub_answer"] = latest.get("answer", "")
        result["latest_sub_error_kind"] = latest.get("error_kind", "")
    if "confidence_score" in update and update["confidence_score"]:
        result["confidence_score"] = update["confidence_score"]
    return result


def langfuse_ycs_input(
    *,
    question: str,
    route: str,
    force_mode: str,
    channel_ids: list[str],
) -> dict:
    return {
        "question_chars": len(question),
        "route": route,
        "force_mode": force_mode or "",
        "channel_count": len(channel_ids or []),
    }


def langfuse_ycs_output(
    *,
    status: str,
    answer: str,
    mode: str,
    grounded: bool,
    citations: list,
    sub_questions: list | None = None,
    confidence_score: float | None = None,
    error: str | None = None,
) -> dict:
    output = {
        "status": status,
        "answer_chars": len(answer),
        "mode": mode or "",
        "grounded": bool(grounded),
        "citation_count": len(citations or []),
    }
    if sub_questions is not None:
        output["sub_question_count"] = len(sub_questions or [])
    if confidence_score is not None:
        output["confidence_score"] = confidence_score
    if error:
        output["has_error"] = True
    return output
