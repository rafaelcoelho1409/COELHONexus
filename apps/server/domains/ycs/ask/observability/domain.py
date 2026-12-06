"""YCS observability domain — pure LangFuse payload builders (no I/O)."""
from __future__ import annotations


def langfuse_ycs_input(
    *,
    question: str,
    route: str,
    force_mode: str,
    channel_ids: list[str],
    thread_id: str,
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
