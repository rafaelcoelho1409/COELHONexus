"""DeepAgent relevance grading and minimum-evidence gate for BD Ask."""

from __future__ import annotations
import logging
import domains
from ...... import agents, graphs, skills

from langgraph.runtime import Runtime


logger = logging.getLogger(__name__)


def retry_available(state: dict) -> bool:
    """Return whether one bounded retrieval retry can still improve coverage."""
    mode = str(state.get("mode", ""))
    return bool(
        not state.get("grading_error_type")
        and mode in {"standard", "deep"}
        and (
            state.get("retrieval_coverage") != "adequate"
            or not state.get("retrieval_sufficient")
        )
        and int(state.get("retry_count", 0))
        < graphs.ask.adaptive.params.MAX_RETRIEVAL_RETRIES
    )


async def grade_evidence(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    documents = state.get("retrieved_evidence") or state.get("documents") or []
    previously_graded = state.get("graded_evidence") or []
    domains.settings.llm_counter.service.set_node(node="grade_documents")
    if not documents:
        result = {
            "documents": previously_graded,
            "graded_evidence": previously_graded,
            "retrieval_sufficient": False,
            "retrieval_coverage": "insufficient",
            "grading_reasoning": "No retrieved records were available to assess.",
            "retrieval_followup_queries": [],
            "document_count": len(previously_graded),
        }
        result["grading_diagnostics"] = {
            "candidate_count": 0,
            "relevant_count": len(previously_graded),
            "coverage": "insufficient",
            "retry_available": retry_available({**state, **result}),
        }
        return result
    try:
        assessment = await agents.ask.service.invoke(
            runtime.context.grader,
            agents.ask.schemas.EvidenceGrades,
            {
                "question": state.get("question", ""),
                "sub_questions": state.get("queries") or state.get("sub_questions", []),
                "evidence": [
                    {
                        "id": item.get("id"),
                        "text": item.get("text", "")[:1200],
                        "source": item.get("source"),
                    }
                    for item in documents
                ],
            },
            skill_files=skills.service.files_for("ask_grader"),
        )
        relevant_by_id = {
            str(item.get("id")): item for item in documents if item.get("id")
        }
        ranked_ids = list(
            dict.fromkeys(
                str(item)
                for item in assessment.relevant_evidence_ids
                if str(item) in relevant_by_id
            )
        )
        relevant = [relevant_by_id[item] for item in ranked_ids]
        if previously_graded:
            relevant = (
                domains.bd.ingestion.ai.retrieval_index.retrieval.service.fuse_evidence(
                    [previously_graded, relevant]
                )
            )
            prior_ids = [
                str(item.get("id")) for item in previously_graded if item.get("id")
            ]
            rank_order = {}
            for item_id in [*ranked_ids, *prior_ids]:
                rank_order.setdefault(item_id, len(rank_order))
            relevant.sort(
                key=lambda item: rank_order.get(str(item.get("id")), len(rank_order))
            )
        coverage = assessment.coverage
        reasoning = assessment.reasoning

        followup_queries = []
        current_queries = {
            " ".join(str(query).split()).casefold()
            for query in [
                *(state.get("retrieval_diagnostics") or {}).get("queries", []),
                *(state.get("retrieval_queries") or state.get("queries") or []),
            ]
        }
        for query in assessment.followup_queries:
            normalized = " ".join(str(query).split())[:1000].strip()
            if normalized and normalized.casefold() not in current_queries:
                followup_queries.append(normalized)
        followup_queries = list(dict.fromkeys(followup_queries))[:2]
        enough = bool(relevant) and coverage == "adequate"
        answer_evidence = relevant
        retry_exhausted = (
            int(state.get("retry_count", 0))
            >= graphs.ask.adaptive.params.MAX_RETRIEVAL_RETRIES
        )
        if not answer_evidence and retry_exhausted:
            # Do not let the answerer turn candidates the grader rejected into claims.
            answer_evidence = []
        result = {
            "documents": answer_evidence,
            "graded_evidence": relevant,
            "document_count": len(answer_evidence),
            "retrieval_sufficient": enough,
            "retrieval_coverage": coverage,
            "grading_reasoning": reasoning,
            "retrieval_followup_queries": followup_queries,
            "grading_error_type": "",
            "grading_diagnostics": {
                "candidate_count": len(documents),
                "relevant_count": len(relevant),
                "coverage": coverage,
                "reasoning": reasoning[:600],
                "followup_queries": followup_queries,
                "followup_query_count": len(followup_queries),
                "error_type": "",
            },
        }
        result["grading_diagnostics"]["retry_available"] = retry_available(
            {**state, **result}
        )
        return result
    except Exception as error:
        logger.exception("BD Ask evidence grading failed")
        error_type = agents.ask.service.failure_type(error)
        # Keep evidence for a safe answer attempt, but never treat a failed judge as approval.
        retained = previously_graded or documents
        result = {
            "documents": retained,
            "graded_evidence": previously_graded,
            "document_count": len(retained),
            "retrieval_sufficient": False,
            "retrieval_coverage": "unknown",
            "grading_reasoning": "Evidence grading failed, so coverage could not be established.",
            "retrieval_followup_queries": [],
            "grading_error_type": error_type,
            "grading_diagnostics": {
                "candidate_count": len(documents),
                "relevant_count": 0,
                "retained_prior_count": len(previously_graded),
                "retained_count": len(retained),
                "coverage": "unknown",
                "error_type": error_type,
            },
        }
        result["grading_diagnostics"]["retry_available"] = False
        return result
