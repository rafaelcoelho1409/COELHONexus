"""YCS transcript evidence grading adapter."""
from __future__ import annotations

import logging

import domains
from ...... import agents
from .. import evidence


logger = logging.getLogger(__name__)


def retry_available(state: dict, max_retries: int = 1) -> bool:
    """Return whether Standard or Deep can make a bounded coverage retry."""
    return bool(
        str(state.get("mode") or "").casefold() in {"standard", "deep"}
        and not state.get("grading_error_type")
        and (
            state.get("retrieval_coverage") != "adequate"
            or not state.get("retrieval_sufficient")
        )
        and int(state.get("retry_count", 0))
        < max_retries
    )


async def grade_evidence(state: dict, grader, structured_grader=None) -> dict:
    mode = str(state.get("mode") or "").casefold()
    if mode in {"fast", "standard", "deep"}:
        return await grade_structured_evidence(
            state,
            structured_grader,
            mode=mode,
        )
    return await domains.ycs.ask.rag.standard.nodes.grade.node.grade_documents(
        state, grader
    )


async def grade_structured_evidence(state: dict, grader, *, mode: str) -> dict:
    """Grade YCS transcript evidence with BD Ask's structured coverage contract."""
    # On a retry, prioritize this round's new passages, then use YCS's retained
    # pool so earlier useful evidence remains available to the grader/answerer.
    documents: list = []
    seen_ids: set[str] = set()
    for document in [
        *(state.get("documents") or []),
        *(state.get("pre_grade_documents") or []),
    ]:
        item_id = evidence.evidence_id(document)
        if item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        documents.append(document)
        if len(documents) >= 12:
            break
    records = [evidence.evidence_record(item) for item in documents]
    domains.settings.llm_counter.service.set_node(node = "grade_documents")
    base = {
        "documents": [],
        "document_count": 0,
        "retrieval_sufficient": False,
        "retrieval_coverage": "insufficient",
        "grading_reasoning": "No retrieved transcript passages were available to assess.",
        "retrieval_followup_queries": [],
        "grading_error_type": "",
        "grading_diagnostics": {
            "candidate_count": len(records),
            "relevant_count": 0,
            "coverage": "insufficient",
            "error_type": "",
        },
    }
    if not records:
        base["grading_diagnostics"]["retry_available"] = retry_available(
            {**state, **base}
        )
        return base

    try:
        grading_records = records if mode == "fast" else [
            {**record, "text": str(record.get("text") or "")[:1200]}
            for record in records
        ]
        assessment = await agents.ask.service.invoke(
            grader,
            agents.ask.schemas.EvidenceGrades,
            {
                "question": state.get("question", ""),
                "mode": mode,
                "sub_questions": state.get("queries") or [],
                "research_plan": state.get("research_plan", ""),
                "evidence": grading_records,
            },
        )
        docs_by_id = {item["id"]: doc for item, doc in zip(records, documents)}
        relevant_ids = list(dict.fromkeys(
            str(item)
            for item in assessment.relevant_evidence_ids
            if str(item) in docs_by_id
        ))
        relevant = [docs_by_id[item] for item in relevant_ids]
        coverage = assessment.coverage
        current_queries = {
            " ".join(str(query).split()).casefold()
            for query in [
                state.get("search_query") or "",
                *(state.get("retrieval_queries") or []),
                *(state.get("queries") or []),
            ]
        }
        followups = list(dict.fromkeys(
            normalized
            for item in assessment.followup_queries
            if (normalized := " ".join(str(item).split())[:1000].strip())
            and normalized.casefold() not in current_queries
        ))[:2]
        reasoning = str(assessment.reasoning or "")
        result = {
            "documents": relevant,
            "document_count": len(relevant),
            "retrieval_sufficient": bool(relevant) and coverage == "adequate",
            "retrieval_coverage": coverage,
            "grading_reasoning": reasoning,
            "retrieval_followup_queries": followups,
            "grading_error_type": "",
            "grading_diagnostics": {
                "candidate_count": len(records),
                "relevant_count": len(relevant),
                "coverage": coverage,
                "reasoning": reasoning[:600],
                "followup_queries": followups,
                "error_type": "",
            },
        }
        result["grading_diagnostics"]["retry_available"] = retry_available(
            {**state, **result}
        )
        return result
    except Exception as error:  # noqa: BLE001 — failed grading must fail closed.
        logger.exception("YCS Ask %s evidence grading failed", mode.title())
        error_type = agents.ask.service.failure_type(error)
        return {
            **base,
            "documents": documents,
            "document_count": len(documents),
            "retrieval_coverage": "unknown",
            "grading_reasoning": "Evidence grading failed, so transcript support could not be established.",
            "grading_error_type": error_type,
            "grading_diagnostics": {
                **base["grading_diagnostics"],
                "coverage": "unknown",
                "error_type": error_type,
                "retry_available": False,
            },
        }


def after_grade(state: dict, config) -> str:
    mode = str(state.get("mode") or "").casefold()
    if mode == "fast":
        return "generate"
    if mode in {"standard", "deep"}:
        if retry_available(state):
            return "rewrite_query"
        return "synthesize" if mode == "deep" else "generate"
    return domains.ycs.ask.rag.standard.graph.decide_after_grading(state, config)
