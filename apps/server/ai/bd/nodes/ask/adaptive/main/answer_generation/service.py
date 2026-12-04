"""Book-evidence answer generation for BD Ask."""
from __future__ import annotations
import domains
from ...... import agents, graphs

import logging

from langgraph.runtime import Runtime


logger = logging.getLogger(__name__)


def _render_supported_claims(answer, documents: list[dict], claim_limit: int):
    """Keep only atomic claims whose cited IDs are present in this evidence set."""
    available_ids = {
        str(item.get("id"))
        for item in documents
        if isinstance(item, dict) and item.get("id")
    }
    evidence_ids: list[str] = []
    rendered_claims: list[str] = []
    generation_claims: list[dict[str, list[str] | str]] = []
    for claim in answer.claims[:claim_limit]:
        text = claim.text.strip()
        claim_ids = list(dict.fromkeys(
            str(item) for item in claim.evidence_ids
            if str(item) in available_ids
        ))
        if not text or not claim_ids:
            continue
        new_ids = [item for item in claim_ids if item not in evidence_ids]
        if len(evidence_ids) + len(new_ids) > 12:
            new_ids = new_ids[:12 - len(evidence_ids)]
            claim_ids = [item for item in claim_ids if item in evidence_ids or item in new_ids]
        if not claim_ids:
            continue
        evidence_ids.extend(new_ids)
        generation_claims.append({"text": text, "evidence_ids": claim_ids})
        rendered_claims.append(
            f"{text} {' '.join(f'[[{item}]]' for item in claim_ids)}"
        )
    return rendered_claims, generation_claims, evidence_ids


async def generate_answer(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    domains.settings.llm_counter.service.set_node(node = "generate" if state.get("mode") != "deep" else "synthesize")
    if state.get("grading_error_type"):
        return {
            "generation": (
                "I retrieved passages from the book, but the evidence check failed, "
                "so I can't reliably determine which passages support your question. "
                "Please retry the question."
            ),
            "generation_abstention_reason": "evidence_grading_unavailable",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": False,
        }
    if state.get("retrieval_coverage") == "insufficient":
        if state.get("external_search_status") == "unavailable":
            return {
                "generation": (
                    "The configured WebSearch source was unavailable, so I couldn't verify "
                    "current developments. The selected book's indexed passages do not provide "
                    "relevant evidence for this topic. Please retry after the search connection is restored."
                ),
                "generation_abstention_reason": "external_search_unavailable",
                "evidence_ids": [],
                "generation_claims": [],
                "generation_recovery_attempted": False,
            }
        return {
            "generation": (
                "I searched the indexed book but couldn't identify passages that directly "
                "support an answer. Please name the conclusion you want to examine or narrow the question."
            ),
            "generation_abstention_reason": "insufficient_relevant_evidence",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": False,
        }
    documents = state.get("documents") or []
    payload = {
        "book_id": runtime.context.book_id,
        "question": state.get("question", ""),
        "mode": state.get("mode", "standard"),
        "sub_questions": state.get("queries") or state.get("sub_questions", []),
        "research_plan": state.get("research_plan", ""),
        "retrieval_coverage": state.get("retrieval_coverage", "unknown"),
        "grading_reasoning": state.get("grading_reasoning", ""),
        "conversation_history": state.get("conversation_history", [])[-4:],
        "evidence": documents,
        "external_search_status": state.get("external_search_status", "not_requested"),
        "instruction": (
            "The evidence list is empty"
            if not documents
            else "Answer only from these evidence records."
        ),
    }
    try:
        answer = await agents.ask.service.invoke(
            runtime.context.answerer,
            agents.ask.schemas.EvidenceAnswer,
            payload,
        )
    except Exception as error:  # noqa: BLE001 — return a safe state when generation is unavailable.
        logger.exception("BD Ask answer generation failed")
        return {
            "generation": "",
            "evidence_ids": [],
            "generation_error_type": type(error).__name__,
        }
    claim_limit = {"fast": 4, "standard": 7, "deep": 12}.get(
        str(state.get("mode", "standard")),
        7,
    )
    rendered_claims, generation_claims, evidence_ids = _render_supported_claims(
        answer,
        documents,
        claim_limit,
    )
    recovery_attempted = False
    if (
        not rendered_claims
        and documents
        and state.get("retrieval_coverage") in {"adequate", "partial"}
        and not state.get("grading_error_type")
    ):
        recovery_attempted = True
        recovery_payload = {
            **payload,
            "sub_questions": [],
            "research_plan": (
                "Answer the original question from the retrieved passages. "
                "Prioritize the strongest directly supported points over exhaustive coverage."
            ),
            "instruction": (
                "Your first draft returned no claims, but the evidence grader found relevant records. "
                "Reassess the supplied records for one to four narrow claims that directly answer "
                "the original question. Do not require every planned facet to be covered. Distinguish "
                "an author's conclusion from evidence supporting it. Cite only exact record IDs that "
                "directly support each claim. If no record supports even one direct claim, abstain."
            ),
        }
        try:
            answer = await agents.ask.service.invoke(
                runtime.context.answerer,
                agents.ask.schemas.EvidenceAnswer,
                recovery_payload,
            )
            rendered_claims, generation_claims, evidence_ids = _render_supported_claims(
                answer,
                documents,
                min(claim_limit, 4),
            )
        except Exception:  # noqa: BLE001 — retain the safe abstention after a failed recovery.
            logger.exception("BD Ask answer recovery failed")
    if not rendered_claims:
        generation = (
            "I could not verify a direct answer from the retrieved passages."
            if documents
            else "No indexed evidence was retrieved for this question."
        )
        return {
            "generation": generation,
            "generation_abstention_reason": "no_supported_claims",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": recovery_attempted,
        }
    return {
        "generation": "\n\n".join(rendered_claims),
        "generation_abstention_reason": "",
        "evidence_ids": evidence_ids,
        "generation_claims": generation_claims,
        "generation_recovery_attempted": recovery_attempted,
    }
