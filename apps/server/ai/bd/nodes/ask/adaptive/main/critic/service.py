"""Evidence verification and fallback responses for BD Ask."""

from __future__ import annotations
import domains
from . import patterns
from .. import format_citations
from ...... import agents, graphs

import logging
import re

from langgraph.runtime import Runtime


logger = logging.getLogger(__name__)


async def verify_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    domains.settings.llm_counter.service.set_node(node="critic")
    documents = state.get("documents") or []
    document_ids = {str(item.get("id")) for item in documents if item.get("id")}
    evidence_ids = [str(item) for item in state.get("evidence_ids", [])]
    generation = str(state.get("generation", ""))
    inline_ids = []
    inline_matches = list(
        format_citations.patterns.INLINE_EVIDENCE_IDS_RE.finditer(generation)
    )
    recognized_bracket_markers = set()
    for match in inline_matches:
        raw_ids = match.group("parenthesized") or match.group("bracketed") or ""
        inline_ids.extend(part.strip() for part in raw_ids.split(",") if part.strip())
        if match.group("bracketed"):
            recognized_bracket_markers.add(match.group("bracketed").strip())
    bracket_markers = re.findall(r"\[\[([^\]\n]{1,200})\]\]", generation)
    has_unparsed_reference = any(
        marker.strip() not in recognized_bracket_markers for marker in bracket_markers
    )
    if state.get("generation_error_type"):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "answer_generation_unavailable",
            "verification_error_type": str(state["generation_error_type"])[:100],
            "verification_diagnostics": {
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": (
                "I could not produce a verifiable answer from the retrieved evidence. "
                "Please try again or narrow the question."
            ),
            "citations": [],
            "evidence_ids": [],
        }
    if state.get("grading_error_type"):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "evidence_grading_unavailable",
            "verification_error_type": str(state["grading_error_type"])[:100],
            "verification_diagnostics": {
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "citations": [],
            "evidence_ids": [],
        }
    if state.get("generation_abstention_reason"):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "abstained_insufficient_evidence",
            "verification_diagnostics": {
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "citations": [],
            "evidence_ids": [],
        }
    if patterns.PROTOCOL_LEAK_RE.search(generation):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "malformed_answer",
            "verification_diagnostics": {
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": (
                "I could not verify an answer from the cited book or search evidence. "
                "Please try a narrower question."
            ),
            "citations": [],
            "evidence_ids": [],
        }
    if (
        not evidence_ids
        or any(item not in document_ids for item in evidence_ids)
        or has_unparsed_reference
        or any(
            item not in evidence_ids or item not in document_ids for item in inline_ids
        )
    ):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": (
                "missing_evidence_references"
                if not evidence_ids
                else "invalid_evidence_references"
            ),
            "verification_diagnostics": {
                "evidence_id_count": len(evidence_ids),
                "invalid_evidence_id_count": sum(
                    item not in document_ids for item in evidence_ids
                ),
                "inline_reference_count": len(inline_ids),
                "invalid_inline_reference_count": sum(
                    item not in evidence_ids or item not in document_ids
                    for item in inline_ids
                ),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": (
                "I could not verify an answer from the cited book or search evidence. "
                "Please try a narrower question."
            ),
            "citations": [],
        }
    claims = state.get("generation_claims") or []
    if not isinstance(claims, list) or not claims:
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "missing_atomic_claims",
            "verification_diagnostics": {
                "claim_count": 0,
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": "I could not verify an answer from the cited book evidence.",
            "citations": [],
            "evidence_ids": [],
        }

    claim_payload = []
    for claim_index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            claim_payload = []
            break
        claim_text = str(claim.get("text") or "").strip()
        claim_ids = list(
            dict.fromkeys(str(item) for item in claim.get("evidence_ids", []))
        )
        if (
            not claim_text
            or not claim_ids
            or any(
                item not in document_ids or item not in evidence_ids
                for item in claim_ids
            )
        ):
            claim_payload = []
            break
        claim_payload.append(
            {
                "claim_index": claim_index,
                "text": claim_text,
                "evidence_ids": claim_ids,
            }
        )
    if len(claim_payload) != len(claims):
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "invalid_atomic_claims",
            "verification_diagnostics": {
                "claim_count": len(claims),
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": "I could not verify an answer from the cited book evidence.",
            "citations": [],
            "evidence_ids": [],
        }
    try:
        result = await agents.ask.service.invoke(
            runtime.context.critic,
            agents.ask.schemas.EvidenceAssessment,
            {
                "question": state.get("question", ""),
                "claims": claim_payload,
                "evidence": documents,
            },
            skill_name="ask_critic",
        )
    except Exception as error:
        logger.exception("BD Ask answer verification failed")
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "verification_unavailable",
            "verification_error_type": type(error).__name__,
            "verification_diagnostics": {
                "claim_count": len(claim_payload),
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": (
                "I could not verify an answer from the indexed book evidence. "
                "Please try a narrower question."
            ),
            "citations": [],
            "evidence_ids": [],
        }

    review_by_index = {}
    for review in result.claim_reviews:
        if review.claim_index in review_by_index or review.claim_index >= len(
            claim_payload
        ):
            review_by_index = {}
            break
        review_by_index[review.claim_index] = review
    expected_indexes = set(range(len(claim_payload)))
    if set(review_by_index) != expected_indexes:
        await domains.settings.llm_counter.service.bump_current_failure(
            ValueError("BD Ask critic returned an incomplete claim review")
        )
        return {
            "grounded": False,
            "confidence_score": 0.0,
            "verification_status": "incomplete_claim_review",
            "verification_error_type": "IncompleteClaimReview",
            "verification_diagnostics": {
                "claim_count": len(claim_payload),
                "reviewed_claim_count": len(review_by_index),
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": "I could not verify every answer claim against the indexed book evidence.",
            "citations": [],
            "evidence_ids": [],
        }

    supported_indexes = {
        index for index, review in review_by_index.items() if review.supported
    }
    unsupported_indexes = expected_indexes - supported_indexes
    supported_claims = [
        claim_payload[index]
        for index in range(len(claim_payload))
        if index in supported_indexes
    ]
    if not supported_claims:
        return {
            "grounded": False,
            "confidence_score": result.confidence_score,
            "verification_status": "unsupported",
            "verification_reasoning": result.reasoning,
            "verification_diagnostics": {
                "claim_count": len(claim_payload),
                "reviewed_claim_count": len(review_by_index),
                "unsupported_claim_count": len(unsupported_indexes),
                "evidence_id_count": len(evidence_ids),
                "document_count": len(documents),
                "answer_chars": len(generation),
            },
            "generation": (
                "The retrieved passages did not establish a reliable answer. "
                "Please specify which conclusion you want to examine."
            ),
            "citations": [],
            "evidence_ids": [],
        }
    approved_evidence_ids = list(
        dict.fromkeys(
            evidence_id
            for claim in supported_claims
            for evidence_id in claim["evidence_ids"]
        )
    )
    verified_generation = "\n\n".join(
        f"{claim['text']} {' '.join(f'[[{item}]]' for item in claim['evidence_ids'])}"
        for claim in supported_claims
    )
    return {
        "grounded": True,
        "confidence_score": result.confidence_score,
        "verification_status": (
            "supported_with_claims_removed" if unsupported_indexes else "supported"
        ),
        "verification_reasoning": (
            f"{result.reasoning} Unsupported claims removed: {len(unsupported_indexes)}."
            if unsupported_indexes
            else result.reasoning
        ),
        "generation": verified_generation,
        "generation_claims": supported_claims,
        "evidence_ids": approved_evidence_ids,
        "verification_diagnostics": {
            "claim_count": len(claim_payload),
            "reviewed_claim_count": len(review_by_index),
            "unsupported_claim_count": len(unsupported_indexes),
            "evidence_id_count": len(approved_evidence_ids),
            "document_count": len(documents),
            "answer_chars": len(verified_generation),
        },
    }
