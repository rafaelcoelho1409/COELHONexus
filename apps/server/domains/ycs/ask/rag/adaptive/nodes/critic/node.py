"""ycs/ask/rag/adaptive/nodes/critic — DEEP-path CRITIC node.

Validates the synthesis against sub-research evidence. On structured-
output failure we default to confidence=0.5 + grounded=True so the
caller still receives a usable envelope (deprecated rationale: prefer
graceful degradation over total failure for DEEP mode).
"""
from __future__ import annotations
import domains
from domains.ycs.ask.observability.service import traced
from . import prompts, schemas
from ... import params, state
from .... import service

import asyncio


@traced("rag.critic")
async def critic(state: state.AdaptiveRAGState, llm) -> dict:
    """LLM-as-critic over the synthesis. Returns
    (confidence_score, grounded) for the response envelope."""
    parts: list[str] = []
    sub_results = [] if state.get("queries") is not None else (state.get("sub_results") or [])
    for sr in sub_results:
        parts.append(f"Q: {sr['sub_question']}\nA: {sr['answer']}")
    for document in (state.get("documents") or [])[
        :params.CRITIC_MAX_EVIDENCE_DOCUMENTS
    ]:
        metadata = getattr(document, "metadata", None) or {}
        title = str(metadata.get("title") or "Untitled video").strip()
        channel = str(metadata.get("channel") or "").strip()
        source = f"[Video: {title}]"
        if channel:
            source += f" [Channel: {channel}]"
        excerpt = (getattr(document, "page_content", "") or "").strip()
        if excerpt:
            parts.append(
                f"{source}\n{excerpt[:params.CRITIC_MAX_EVIDENCE_CHARS]}"
            )
    sub_results_text = "\n---\n".join(parts)

    generation = str(state.get("generation") or "")
    generation_errors = (
        "Synthesis error:",
        "Synthesis didn't complete",
        "Error generating answer:",
    )
    if not generation or generation.startswith(generation_errors):
        return {"confidence_score": 0.0, "grounded": False}
    if not parts:
        return {"confidence_score": 0.0, "grounded": False}

    # default `method="json_schema"` — see
    # `standard/nodes/hallucination/node.py` for the rationale.
    chain = service.resolve_prompt(prompts.CRITIC_PROMPT, "ycs.ask.rag.critic") | llm.with_structured_output(
        schemas.CriticAssessment,
    )
    try:
        domains.settings.llm_counter.service.set_node(node = "critic")
        result = await service.resilient_ainvoke(
            chain,
            {
                "question":     state["question"],
                "synthesis":    generation,
                "sub_results":  sub_results_text,
            },
            operation    = "critic",
            timeout_s    = params.CRITIC_TIMEOUT_S,
            max_attempts = 2,
        )
        return {
            "confidence_score": result.confidence_score,
            "grounded":         result.claims_supported,
        }
    except (asyncio.TimeoutError, Exception):
        return {
            "confidence_score": params.CRITIC_FALLBACK_CONFIDENCE,
            "grounded":         True,
        }
