"""Shared YCS transcript-grounded answer-generation service."""

from __future__ import annotations
import domains
from .. import schemas, service
from .... import skills
from . import agent

import logging


logger = logging.getLogger(__name__)


def _render_supported_claims(answer, records: list[dict], claim_limit: int):
    available_ids = {str(item["id"]) for item in records if item.get("id")}
    rendered: list[str] = []
    claims: list[dict[str, list[str] | str]] = []
    evidence_ids: list[str] = []
    for claim in answer.claims[:claim_limit]:
        text = str(claim.text or "").strip()
        claim_ids = list(
            dict.fromkeys(
                str(item) for item in claim.evidence_ids if str(item) in available_ids
            )
        )
        if not text or not claim_ids:
            continue
        new_ids = [item for item in claim_ids if item not in evidence_ids]
        if len(evidence_ids) + len(new_ids) > 12:
            new_ids = new_ids[: 12 - len(evidence_ids)]
            claim_ids = [
                item for item in claim_ids if item in evidence_ids or item in new_ids
            ]
        if not claim_ids:
            continue
        evidence_ids.extend(new_ids)
        claims.append({"text": text, "evidence_ids": claim_ids})
        rendered.append(f"{text} {' '.join(f'[[{item}]]' for item in claim_ids)}")
    return rendered, claims, evidence_ids


async def generate_answer(state: dict, llm, structured_answerer=None) -> dict:
    mode = str(state.get("mode") or "").casefold()
    if mode not in {"fast", "standard", "deep"}:
        mode = "standard"
    answerer = structured_answerer or agent.answerer(llm)
    return await generate_structured_answer(state, answerer, mode=mode)


async def generate_fast_answer(state: dict, answerer) -> dict:
    """Keep the Fast API adapter while using the structured evidence contract."""
    return await generate_structured_answer(state, answerer, mode="fast")


async def generate_structured_answer(state: dict, answerer, *, mode: str) -> dict:
    """Generate atomic video claims tied to graded transcript passages."""
    domains.settings.llm_counter.service.set_node(
        node="synthesize" if mode == "deep" else "generate"
    )
    evidence_domain = domains.ycs.ask.ai.evidence.domain
    grading_failed = bool(state.get("grading_error_type"))
    documents = evidence_domain.documents_from_state(state.get("documents"))
    pre_grade_documents = evidence_domain.documents_from_state(
        state.get("pre_grade_documents")
    )
    if grading_failed:
        documents = pre_grade_documents or documents
    used_pre_grade_candidates = bool(grading_failed and documents)
    if not documents:
        # A conservative grader can return zero IDs even though retrieval has
        # candidates. Let the answerer draft from that pool; the independent
        # critic still has to verify every claim against the cited passages.
        documents = pre_grade_documents[:12]
        used_pre_grade_candidates = bool(documents)
    records = [
        evidence_domain.evidence_record(item) for item in documents
    ]
    question = str(state.get("question") or "")
    corpus_wide = domains.ycs.ask.ai.retriever.domain.asks_for_corpus_wide_coverage(
        question
    )
    scope_documents = [
        *pre_grade_documents,
        *documents,
    ]
    graph_scope_video_count = max(
        (
            int(item.metadata.get("graph_scope_video_count") or 0)
            for item in scope_documents
            if isinstance(getattr(item, "metadata", None), dict)
        ),
        default=0,
    )
    candidate_video_ids = {
        str(item.metadata.get("parent_video_id") or item.metadata.get("video_id") or "")
        for item in documents
        if isinstance(getattr(item, "metadata", None), dict)
    } - {""}
    candidate_channel_ids = {
        str(item.metadata.get("channel_id") or item.metadata.get("channel") or "")
        for item in documents
        if isinstance(getattr(item, "metadata", None), dict)
    } - {""}
    scope_coverage = (
        "complete"
        if graph_scope_video_count
        and len(candidate_video_ids) >= graph_scope_video_count
        else "partial"
        if graph_scope_video_count
        else "unknown"
    )
    corpus_instruction = (
        " For a corpus-wide request, treat retrieved passages as a sample: do not call a topic "
        "main or recurring based on one video; recurring claims require direct transcript support "
        "from at least two distinct videos. Graph mention counts show indexing prevalence, not "
        "importance. Separate video-specific observations from recurring themes and state that "
        "the result is not exhaustive unless evidence covers the full indexed scope."
        + (
            f" The indexed graph scope contains {graph_scope_video_count} videos, and the evidence "
            f"provided here represents {len(candidate_video_ids)}; explicitly describe the answer "
            "as partial if any indexed videos are unrepresented."
            if graph_scope_video_count
            else ""
        )
        if corpus_wide
        else ""
    )
    # Coverage describes how much of the user's requested scope the corpus
    # supports; it does not mean that every retained passage is irrelevant.
    # Keep useful graded passages and let the answerer/critic return a bounded,
    # cited partial answer when the corpus is incomplete.
    if not records:
        return {
            "generation": "No indexed transcript evidence was retrieved for this question.",
            "generation_abstention_reason": "insufficient_relevant_evidence",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": False,
            "generation_used_pre_grade_candidates": used_pre_grade_candidates,
        }

    payload = {
        "question": question,
        "mode": mode,
        "sub_questions": state.get("queries") or [],
        "research_plan": state.get("research_plan", ""),
        "retrieval_coverage": state.get("retrieval_coverage", "unknown"),
        "grading_reasoning": state.get("grading_reasoning", ""),
        "conversation_history": (state.get("conversation_history") or [])[-4:],
        "evidence": records,
        "evidence_scope": {
            "candidate_video_count": len(candidate_video_ids),
            "candidate_channel_count": len(candidate_channel_ids),
            "indexed_graph_video_count": graph_scope_video_count or None,
            "video_coverage": scope_coverage,
        },
        "evidence_selection": (
            (
                "Evidence grading failed. These are ungraded retrieved candidates; use only "
                "direct transcript support, and the independent critic will verify every claim."
                if grading_failed
                else "Retrieved candidates; the grader selected none. Use only direct transcript "
                "support; the critic will verify every claim."
            )
            if used_pre_grade_candidates
            else "Graded transcript evidence."
        ),
        "instruction": (
            "Answer only from these transcript evidence records. Return supported partial claims "
            "when the corpus is incomplete." + corpus_instruction
        ),
    }
    try:
        answer = await service.invoke(
            answerer,
            schemas.EvidenceAnswer,
            payload,
            skill_files=skills.service.files_for("ask_answerer"),
        )
    except Exception as error:
        logger.exception("YCS Ask %s answer generation failed", mode.title())
        return {
            "generation": (
                "Error generating answer: the configured language model could not "
                "complete this response. Please retry."
            ),
            "evidence_ids": [],
            "generation_claims": [],
            "generation_error_type": service.failure_type(error),
            "generation_recovery_attempted": False,
            "generation_used_pre_grade_candidates": used_pre_grade_candidates,
        }

    claim_limit = {"fast": 4, "standard": 7, "deep": 12}.get(mode, 7)
    rendered, claims, selected_ids = _render_supported_claims(
        answer, records, claim_limit
    )
    recovery_attempted = False
    if not rendered and records:
        recovery_attempted = True
        recovery_payload = {
            **payload,
            "sub_questions": [],
            "research_plan": (
                "Answer the original question from the retrieved transcript passages. "
                "Prioritize the strongest directly supported points over exhaustive coverage."
            ),
            "instruction": (
                "The first draft returned no claims, but the retrieved records are available. "
                "Return up to four concise claims for any supported part of the original question, "
                "even when corpus coverage is incomplete. State that the retrieved sample is limited. "
                "Cite only exact record IDs. Abstain only if none of the records supports any claim."
                + corpus_instruction
            ),
        }
        try:
            answer = await service.invoke(
                answerer,
                schemas.EvidenceAnswer,
                recovery_payload,
                skill_files=skills.service.files_for("ask_answerer"),
            )
            rendered, claims, selected_ids = _render_supported_claims(
                answer, records, min(claim_limit, 4)
            )
        except Exception:
            logger.exception("YCS Ask %s answer recovery failed", mode.title())

    if not rendered:
        logger.warning(
            "YCS Ask %s answerer returned no citeable claims "
            "(evidence_count=%d coverage=%s recovery_attempted=%s)",
            mode.title(),
            len(records),
            str(state.get("retrieval_coverage") or "unknown"),
            recovery_attempted,
        )
        return {
            "generation": (
                "I could not verify a direct answer from the retrieved video transcripts."
                if records
                else "No indexed transcript evidence was retrieved for this question."
            ),
            "generation_abstention_reason": "no_supported_claims",
            "evidence_ids": [],
            "generation_claims": [],
            "generation_recovery_attempted": recovery_attempted,
            "generation_used_pre_grade_candidates": used_pre_grade_candidates,
        }
    return {
        "generation": "\n\n".join(rendered),
        "generation_abstention_reason": "",
        "evidence_ids": selected_ids,
        "generation_claims": claims,
        "generation_recovery_attempted": recovery_attempted,
        "generation_used_pre_grade_candidates": used_pre_grade_candidates,
    }
