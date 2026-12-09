"""YCS transcript evidence critic adapter."""

from __future__ import annotations
import domains
from ...... import agents, skills
from . import params

import logging
import re


logger = logging.getLogger(__name__)


async def verify_answer(state: dict, llm, structured_critic=None) -> dict:
    mode = str(state.get("mode") or "").casefold()
    critic = structured_critic or agents.ask.critic.agent.critic(llm)
    return await verify_structured_answer(
        state,
        critic,
        mode=mode if mode in {"fast", "standard", "deep"} else "standard",
    )


async def verify_fast_answer(state: dict, critic) -> dict:
    """Keep the Fast API adapter while using YCS's structured claim review."""
    return await verify_structured_answer(state, critic, mode="fast")


async def verify_structured_answer(state: dict, critic, *, mode: str) -> dict:
    """Verify every structured answer claim against its cited transcript passages."""
    domains.settings.llm_counter.service.set_node(node="critic")
    evidence_domain = domains.ycs.ask.ai.evidence.domain
    selected_ids = [str(item) for item in state.get("evidence_ids") or []]
    documents = evidence_domain.documents_from_state(state.get("documents"))
    pre_grade_documents = evidence_domain.documents_from_state(
        state.get("pre_grade_documents")
    )
    if state.get("generation_used_pre_grade_candidates"):
        documents = pre_grade_documents or documents

    documents_by_id = {}
    for document in documents:
        item_id = domains.ycs.ask.ai.evidence.domain.evidence_id(document)
        if item_id in selected_ids:
            documents_by_id.setdefault(item_id, document)
    documents = [
        documents_by_id[item_id]
        for item_id in dict.fromkeys(selected_ids)
        if item_id in documents_by_id
    ]
    text_limit = params.CRITIC_MAX_EVIDENCE_CHARS
    records = [
        {
            **record,
            "text": str(record.get("text") or "")[:text_limit],
        }
        for record in (
            evidence_domain.evidence_record(item) for item in documents
        )
    ]
    document_ids = {item["id"] for item in records}
    generation = str(state.get("generation") or "")

    grading_unavailable_without_fallback = bool(
        state.get("grading_error_type")
        and not state.get("generation_used_pre_grade_candidates")
    )
    if state.get("generation_error_type") or grading_unavailable_without_fallback:
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": (
                "answer_generation_unavailable"
                if state.get("generation_error_type")
                else "evidence_grading_unavailable"
            ),
            "citations": [],
            "evidence_ids": [],
        }
    if state.get("generation_abstention_reason"):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "abstained_insufficient_evidence",
            "citations": [],
            "evidence_ids": [],
        }

    claims = state.get("generation_claims") or []
    if (
        not claims
        or not selected_ids
        or any(item not in document_ids for item in selected_ids)
    ):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "missing_or_invalid_evidence_references",
            "generation": "I could not verify an answer from the retrieved video transcripts.",
            "citations": [],
            "evidence_ids": [],
        }

    claim_payload = []
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            claim_payload = []
            break
        text = str(claim.get("text") or "").strip()
        claim_ids = list(
            dict.fromkeys(str(item) for item in claim.get("evidence_ids", []))
        )
        if (
            not text
            or not claim_ids
            or any(
                item not in document_ids or item not in selected_ids
                for item in claim_ids
            )
        ):
            claim_payload = []
            break
        claim_payload.append(
            {
                "claim_index": index,
                "text": text,
                "evidence_ids": claim_ids,
            }
        )
    if len(claim_payload) != len(claims):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "invalid_atomic_claims",
            "generation": "I could not verify an answer from the retrieved video transcripts.",
            "citations": [],
            "evidence_ids": [],
        }

    marker_ids = [
        item.strip()
        for marker in re.findall(r"\[\[([^\]\n]{1,200})\]\]", generation)
        for item in marker.split(",")
        if item.strip()
    ]
    claim_ids = [item for claim in claim_payload for item in claim["evidence_ids"]]
    if (
        not marker_ids
        or any(item not in selected_ids for item in marker_ids)
        or set(marker_ids) != set(claim_ids)
    ):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "invalid_inline_evidence_references",
            "generation": "I could not verify an answer from the retrieved video transcripts.",
            "citations": [],
            "evidence_ids": [],
        }

    try:
        assessment = await agents.ask.service.invoke(
            critic,
            agents.ask.schemas.EvidenceAssessment,
            {
                "question": state.get("question", ""),
                "claims": claim_payload,
                "evidence": records,
            },
            timeout_s=(
                agents.ask.params.DEEP_CRITIC_TIMEOUT_S
                if mode == "deep"
                else agents.ask.params.CRITIC_TIMEOUT_S
            ),
            skill_files=skills.service.files_for("ask_critic"),
        )
    except Exception as error:
        logger.exception("YCS Ask %s answer verification failed", mode.title())
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "verification_unavailable",
            "verification_error_type": type(error).__name__,
            "generation": (
                "I could not verify an answer from the retrieved video evidence. "
                "Please try a narrower question."
            ),
            "citations": [],
            "evidence_ids": [],
        }

    reviews_by_index = {}
    for review in assessment.claim_reviews:
        if review.claim_index in reviews_by_index or review.claim_index >= len(
            claim_payload
        ):
            reviews_by_index = {}
            break
        reviews_by_index[review.claim_index] = review
    expected_indexes = set(range(len(claim_payload)))
    if set(reviews_by_index) != expected_indexes:
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "incomplete_claim_review",
            "generation": "I could not verify every answer claim against the retrieved video evidence.",
            "citations": [],
            "evidence_ids": [],
        }

    supported_claims = [
        claim_payload[index]
        for index in range(len(claim_payload))
        if reviews_by_index[index].supported
    ]
    if not supported_claims:
        return {
            "grounded": False,
            "confidence_score": assessment.confidence_score,
            "verification_status": "unsupported",
            "verification_reasoning": assessment.reasoning,
            "generation": "The retrieved video transcripts did not establish a reliable answer.",
            "citations": [],
            "evidence_ids": [],
        }

    approved_ids = list(
        dict.fromkeys(
            item for claim in supported_claims for item in claim["evidence_ids"]
        )
    )
    verified_generation = "\n\n".join(
        f"{claim['text']} {' '.join(f'[[{item}]]' for item in claim['evidence_ids'])}"
        for claim in supported_claims
    )
    unsupported_count = len(claim_payload) - len(supported_claims)
    return {
        "grounded": True,
        "confidence_score": assessment.confidence_score,
        "verification_status": "supported_with_claims_removed"
        if unsupported_count
        else "supported",
        "verification_reasoning": (
            f"{assessment.reasoning} Unsupported claims removed: {unsupported_count}."
            if unsupported_count
            else assessment.reasoning
        ),
        "generation": verified_generation,
        "generation_claims": supported_claims,
        "evidence_ids": approved_ids,
    }
