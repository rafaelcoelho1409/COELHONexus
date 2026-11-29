"""DeepAgent relevance grading and minimum-evidence gate for BD Ask."""
from __future__ import annotations
import domains
from ...... import agents, graphs

from langgraph.runtime import Runtime


async def grade_evidence(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    documents = state.get("retrieved_evidence") or state.get("documents") or []
    previously_graded = state.get("graded_evidence") or []
    domains.settings.llm_counter.service.set_node(node = "grade_documents")
    if not documents:
        return {
            "documents": previously_graded,
            "graded_evidence": previously_graded,
            "retrieval_sufficient": False,
            "retrieval_coverage": "insufficient",
            "document_count": len(previously_graded),
        }
    try:
        assessment = await agents.ask.service.invoke(
            runtime.context.grader,
            agents.ask.schemas.EvidenceGrades,
            {
                "question": state.get("question", ""),
                "sub_questions": state.get("sub_questions", []),
                "evidence": [
                    {"id": item.get("id"), "text": item.get("text", "")[:1200], "source": item.get("source")}
                    for item in documents
                ],
            },
            skill_role = "ask_grader",
        )
        relevant_ids = set(assessment.relevant_evidence_ids)
        relevant = [item for item in documents if item.get("id") in relevant_ids]
        if previously_graded:
            relevant = domains.bd.rag.ai.retrieval.service.fuse_evidence(
                [previously_graded, relevant]
            )
        enough = bool(relevant) and assessment.coverage != "insufficient"
        answer_evidence = relevant
        retry_exhausted = (
            int(state.get("retry_count", 0))
            >= graphs.ask.adaptive.params.MAX_RETRIEVAL_RETRIES
        )
        if not answer_evidence and retry_exhausted:
            # Give the answerer one bounded chance to identify support in retrieved
            # candidates; the critic still has to verify every cited claim.
            answer_evidence = documents
        return {
            "documents": answer_evidence,
            "graded_evidence": relevant,
            "document_count": len(answer_evidence),
            "retrieval_sufficient": enough,
            "retrieval_coverage": assessment.coverage,
        }
    except Exception:  # noqa: BLE001 — grading failures must route to the bounded query-rewrite fallback.
        # Keep evidence for a safe answer attempt, but never treat a failed judge as approval.
        retained = previously_graded or documents
        return {
            "documents": retained,
            "graded_evidence": previously_graded,
            "document_count": len(retained),
            "retrieval_sufficient": False,
            "retrieval_coverage": "unknown",
        }
