"""YCS transcript-grounded answer generation adapter."""
from __future__ import annotations

import logging

import domains
from ...... import agents
from .. import evidence


logger = logging.getLogger(__name__)


def _render_supported_claims(answer, records: list[dict], claim_limit: int):
    available_ids = {str(item["id"]) for item in records if item.get("id")}
    rendered: list[str] = []
    claims: list[dict[str, list[str] | str]] = []
    evidence_ids: list[str] = []
    for claim in answer.claims[:claim_limit]:
        text = str(claim.text or "").strip()
        claim_ids = list(dict.fromkeys(
            str(item) for item in claim.evidence_ids
            if str(item) in available_ids
        ))
        if not text or not claim_ids:
            continue
        new_ids = [item for item in claim_ids if item not in evidence_ids]
        if len(evidence_ids) + len(new_ids) > 12:
            new_ids = new_ids[:12 - len(evidence_ids)]
            claim_ids = [
                item for item in claim_ids
                if item in evidence_ids or item in new_ids
            ]
        if not claim_ids:
            continue
        evidence_ids.extend(new_ids)
        claims.append({"text": text, "evidence_ids": claim_ids})
        rendered.append(f"{text} {' '.join(f'[[{item}]]' for item in claim_ids)}")
    return rendered, claims, evidence_ids


async def generate_answer(state: dict, llm, structured_answerer=None) -> dict:
    mode = str(state.get("mode") or "").casefold()
    if mode in {"fast", "standard"} or (
        mode == "deep" and structured_answerer is not None
    ):
        return await generate_structured_answer(state, structured_answerer, mode=mode)
    return await domains.ycs.ask.rag.standard.nodes.generate.node.generate(
        state, llm
    )


async def generate_fast_answer(state: dict, answerer) -> dict:
    """Keep the Fast API adapter while using the structured evidence contract."""
    return await generate_structured_answer(state, answerer, mode="fast")


async def generate_structured_answer(state: dict, answerer, *, mode: str) -> dict:
    """Generate atomic video claims tied to graded transcript passages."""
    domains.settings.llm_counter.service.set_node(
        node = "synthesize" if mode == "deep" else "generate"
    )
    if state.get("grading_error_type"):
        return {
            "generation": (
                "I retrieved video transcript passages, but the evidence check failed, "
                "so I can't reliably determine which passages support an answer. Please retry."
            ),
            "generation_abstention_reason": "evidence_grading_unavailable",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": False,
        }
    documents = list(state.get("documents") or [])
    records = [evidence.evidence_record(item) for item in documents]
    if state.get("retrieval_coverage") == "insufficient" or not records:
        return {
            "generation": "No indexed transcript evidence was retrieved for this question.",
            "generation_abstention_reason": "insufficient_relevant_evidence",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": False,
        }

    payload = {
        "question": state.get("question", ""),
        "mode": mode,
        "sub_questions": state.get("queries") or [],
        "research_plan": state.get("research_plan", ""),
        "retrieval_coverage": state.get("retrieval_coverage", "unknown"),
        "grading_reasoning": state.get("grading_reasoning", ""),
        "conversation_history": (state.get("conversation_history") or [])[-4:],
        "evidence": records,
        "instruction": "Answer only from these transcript evidence records.",
    }
    try:
        answer = await agents.ask.service.invoke(
            answerer, agents.ask.schemas.EvidenceAnswer, payload,
        )
    except Exception as error:  # noqa: BLE001 — return a safe state when generation fails.
        logger.exception("YCS Ask %s answer generation failed", mode.title())
        return {
            "generation": "",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_error_type": type(error).__name__,
            "generation_recovery_attempted": False,
        }

    claim_limit = {"fast": 4, "standard": 7, "deep": 12}.get(mode, 7)
    rendered, claims, selected_ids = _render_supported_claims(
        answer, records, claim_limit
    )
    recovery_attempted = False
    if not rendered and records and state.get("retrieval_coverage") in {"adequate", "partial"}:
        recovery_attempted = True
        recovery_payload = {
            **payload,
            "sub_questions": [],
            "research_plan": (
                "Answer the original question from the retrieved transcript passages. "
                "Prioritize the strongest directly supported points over exhaustive coverage."
            ),
            "instruction": (
                "The first draft returned no claims, but the evidence grader found relevant transcript records. "
                "Try up to four concise claims that directly answer the question. Cite only exact record IDs. "
                "If none is supported, abstain."
            ),
        }
        try:
            answer = await agents.ask.service.invoke(
                answerer, agents.ask.schemas.EvidenceAnswer, recovery_payload,
            )
            rendered, claims, selected_ids = _render_supported_claims(
                answer, records, min(claim_limit, 4)
            )
        except Exception:
            logger.exception("YCS Ask %s answer recovery failed", mode.title())

    if not rendered:
        return {
            "generation": (
                "I could not verify a direct answer from the retrieved video transcripts."
                if records else "No indexed transcript evidence was retrieved for this question."
            ),
            "generation_abstention_reason": "no_supported_claims",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": recovery_attempted,
        }
    return {
        "generation": "\n\n".join(rendered),
        "generation_abstention_reason": "",
        "evidence_ids": selected_ids,
        "generation_claims": claims,
        "generation_recovery_attempted": recovery_attempted,
    }
