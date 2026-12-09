"""YCS transcript evidence grading adapter."""

from __future__ import annotations
import domains
from ...... import agents, skills

import logging


logger = logging.getLogger(__name__)


def _corpus_video_coverage(state: dict, documents: list) -> tuple[int, int]:
    """Return indexed and evidence-represented video counts for corpus-wide asks."""
    if not domains.ycs.ask.ai.retriever.domain.asks_for_corpus_wide_coverage(
        str(state.get("question") or "")
    ):
        return 0, 0

    graph_scope_video_count = 0
    state_documents = domains.ycs.ask.ai.evidence.domain.documents_from_state(
        [
            *(state.get("documents") or []),
            *(state.get("pre_grade_documents") or []),
        ]
    )
    for document in state_documents:
        metadata = getattr(document, "metadata", None)
        if not isinstance(metadata, dict):
            continue
        try:
            graph_scope_video_count = max(
                graph_scope_video_count,
                int(metadata.get("graph_scope_video_count") or 0),
            )
        except (TypeError, ValueError):
            continue

    represented_video_ids = {
        str(
            (getattr(document, "metadata", None) or {}).get("parent_video_id")
            or (getattr(document, "metadata", None) or {}).get("video_id")
            or ""
        )
        for document in documents
    } - {""}
    return graph_scope_video_count, len(represented_video_ids)


def retry_available(state: dict, max_retries: int = 1) -> bool:
    """Return whether Standard or Deep can make a bounded coverage retry."""
    return bool(
        str(state.get("mode") or "").casefold() in {"standard", "deep"}
        and not state.get("grading_error_type")
        and (
            state.get("retrieval_coverage") != "adequate"
            or not state.get("retrieval_sufficient")
        )
        and int(state.get("retry_count", 0)) < max_retries
    )


async def grade_evidence(state: dict, grader) -> dict:
    mode = str(state.get("mode") or "").casefold()
    return await grade_structured_evidence(
        state,
        grader,
        mode=mode or "standard",
    )


async def grade_structured_evidence(state: dict, grader, *, mode: str) -> dict:
    """Grade YCS transcript evidence with BD Ask's structured coverage contract."""
    evidence_domain = domains.ycs.ask.ai.evidence.domain
    # On a retry, prioritize this round's new passages, then use YCS's retained
    # pool so earlier useful evidence remains available to the grader/answerer.
    documents: list = []
    seen_ids: set[str] = set()
    candidate_limit = 8 if mode == "fast" else 12
    for document in [
        *evidence_domain.documents_from_state(state.get("documents")),
        *evidence_domain.documents_from_state(state.get("pre_grade_documents")),
    ]:
        item_id = domains.ycs.ask.ai.evidence.domain.evidence_id(document)
        if item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        documents.append(document)
        if len(documents) >= candidate_limit:
            break
    records = [
        domains.ycs.ask.ai.evidence.domain.evidence_record(item) for item in documents
    ]
    domains.settings.llm_counter.service.set_node(node="grade_documents")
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
        text_limit = 800 if mode == "fast" else 1200
        grading_records = [
            {**record, "text": str(record.get("text") or "")[:text_limit]}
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
            skill_files=skills.service.files_for("ask_grader"),
        )
        docs_by_id = {item["id"]: doc for item, doc in zip(records, documents)}
        relevant_ids = list(
            dict.fromkeys(
                str(item)
                for item in assessment.relevant_evidence_ids
                if str(item) in docs_by_id
            )
        )
        relevant = [docs_by_id[item] for item in relevant_ids]
        coverage = assessment.coverage
        indexed_video_count, represented_video_count = _corpus_video_coverage(
            state,
            relevant,
        )
        missing_video_count = max(
            0,
            indexed_video_count - represented_video_count,
        )
        current_queries = {
            " ".join(str(query).split()).casefold()
            for query in [
                state.get("search_query") or "",
                *(state.get("retrieval_queries") or []),
                *(state.get("queries") or []),
            ]
        }
        followups = list(
            dict.fromkeys(
                normalized
                for item in assessment.followup_queries
                if (normalized := " ".join(str(item).split())[:1000].strip())
                and normalized.casefold() not in current_queries
            )
        )[:2]
        reasoning = str(assessment.reasoning or "")
        if missing_video_count and coverage == "adequate":
            # The grader's content-level judgment cannot call a corpus-wide
            # request adequate if the final evidence omits indexed videos.
            coverage = "partial"
            reasoning = (
                f"Evidence represents {represented_video_count} of "
                f"{indexed_video_count} indexed videos; some remain unrepresented."
            )
        if (
            missing_video_count
            and coverage in {"partial", "insufficient"}
            and not followups
        ):
            followups = [
                (
                    "Find additional transcript evidence from videos not yet represented for: "
                    f"{state.get('question', '')}"
                )[:1000]
            ]
        result = {
            "documents": evidence_domain.documents_to_state(relevant),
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
                "indexed_video_count": indexed_video_count,
                "represented_video_count": represented_video_count,
                "missing_video_count": missing_video_count,
                "error_type": "",
            },
        }
        result["grading_diagnostics"]["retry_available"] = retry_available(
            {**state, **result}
        )
        return result
    except Exception as error:
        logger.exception("YCS Ask %s evidence grading failed", mode.title())
        error_type = agents.ask.service.failure_type(error)
        return {
            **base,
            "documents": evidence_domain.documents_to_state(documents),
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
