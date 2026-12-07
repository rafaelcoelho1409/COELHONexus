"""Fallback answer generation for YCS Ask.

CRAG-style graceful degradation (Yan et al. 2024). Fires when the
STANDARD pipeline's retrieve → grade → rewrite loop exhausts
`max_retries` with zero documents surviving the strict grader.
Produces a real `generation` from:
  - SOFT EVIDENCE: the pre-grade Neo4j + Qdrant retrieval pool
    accumulated across rewrite rounds (`pre_grade_documents`). These
    are the closest matches the corpus has — the strict grader
    rejected them as not directly relevant, but they remain useful
    as topical hints.
  - WEB SEARCH: an external lookup via
    `ai.ycs.tools.web_search.service` (Parallel's free keyless
    MCP endpoint) for explicit online requests or when transcript
    retrieval has no usable evidence. Best-effort for corpus-gap
    fallback; explicit external requests fail closed when no citable
    results are available.
  - CONVERSATION HISTORY: prior chat turns (for meta-questions and
    follow-ups).
  - LLM PARAMETRIC KNOWLEDGE: only for widely-known facts.

Plus surfaces soft-evidence videos and validated external results in
the source rail. Citations are deduped by video ID or source URL."""
from __future__ import annotations
from ai.ycs.tools.web_search import service as web_search_service
from ai.ycs.agents.service import capture_llm_usage, record_llm_failure
from ai.ycs.prompts.service import resolve_prompt
from ai.ycs.agents.ask import messages
import domains
from ai.ycs.agents.ask.telemetry import traced
from . import params, prompts

import asyncio
import time

from langchain_core.documents import Document


def _format_soft_evidence(docs: list[Document]) -> str:
    """Render up to `params.FALLBACK_SOFT_EVIDENCE_FOR_PROMPT` docs as a single
    delimited block suitable for the prompt's `{soft_evidence}` slot.
    Returns a "(no candidate matches)" sentinel string when there
    were zero retrievals — keeps the prompt structure stable for
    the LLM (always has SOMETHING in that slot)."""
    slice_ = (docs or [])[:params.FALLBACK_SOFT_EVIDENCE_FOR_PROMPT]
    if not slice_:
        return (
            "(The retriever returned zero candidate documents — "
            "the corpus appears to have no content close to this "
            "question.)"
        )
    parts: list[str] = []
    for doc in slice_:
        meta = getattr(doc, "metadata", None) or {}
        header = (
            f"[Video: {meta.get('title', 'Unknown')}] "
            f"({meta.get('webpage_url', '')})"
        )
        parts.append(f"{header}\n{doc.page_content}")
    return "\n\n---\n\n".join(parts)


def _format_web_context(raw: str) -> str:
    """Mirrors `_format_soft_evidence`'s always-something-in-the-slot
    contract — a stable sentinel when the search returned nothing
    (missing dependency, network failure, rate limit, or a genuinely
    empty result set) keeps the prompt structure predictable for the
    LLM regardless of why it's empty."""
    text = (raw or "").strip()
    if not text:
        return "(no web search results available)"
    return text


def _related_citations(docs: list[Document]) -> list[dict]:
    """Build a citation list from the soft-evidence pool, deduped by
    `video_id`. Same shape as `cite/node.py::format_citations` so the
    UI's right-rail code path doesn't need to know which node emitted
    them."""
    seen: set[str] = set()
    out: list[dict] = []
    for doc in docs or []:
        meta = getattr(doc, "metadata", None) or {}
        video_id = meta.get("video_id", "")
        if not video_id or video_id in seen:
            continue
        seen.add(video_id)
        out.append({
            "video_id": video_id,
            "title":    meta.get("title", ""),
            "channel":  meta.get("channel", ""),
            "url":      meta.get("webpage_url", ""),
            "source":   meta.get("source", ""),
            "snippet":  (getattr(doc, "page_content", "") or "")[:220].strip(),
        })
        if len(out) >= params.FALLBACK_RELATED_CITATIONS_CAP:
            break
    return out


@traced("rag.fallback_answer")
async def fallback_answer(state: dict, llm) -> dict:
    """Produce a candid answer using soft evidence + history + general
    knowledge when retrieval yields no strict-relevant docs.

    Returns:
      - `generation`: a real string, never empty.
      - `citations`: deduped video cards from the SOFT-EVIDENCE pool
         (surfaced as "related videos" — the rail UI doesn't need to
         distinguish; the answer prose makes the relationship clear).
      - `grounded`: False (explicit — the answer is not strictly
         transcript-grounded; the SSE layer can surface this if/when
         the UI grows a "soft-evidence" badge)."""
    soft_evidence_docs = state.get("pre_grade_documents") or []
    soft_evidence_text = _format_soft_evidence(soft_evidence_docs)
    related_citations  = _related_citations(soft_evidence_docs)
    external_route = state.get("route") == "external_search"
    search_result = (
        {
            "status": state.get("external_search_status") or "failed",
            "context": state.get("external_search_context") or "",
            "citations": state.get("external_search_citations") or [],
        }
        if external_route
        else await web_search_service.search_web_detailed(
            state["question"], session_id = state.get("thread_id"),
        )
    )
    web_context_text = _format_web_context(search_result.get("context", ""))
    external_citations = list(search_result.get("citations") or [])
    result_metadata = {
        "external_search_status": search_result.get("status", "empty"),
        "external_search_citations": external_citations,
    }

    if external_route and search_result.get("status") != "ok":
        message = (
            "The online search could not be completed, so I can't verify a current answer. "
            "Please retry, or ask about the indexed videos instead."
            if search_result.get("status") == "failed"
            else "The online search returned no citable sources for this question, so I can't verify an answer."
        )
        return {
            "generation": message,
            "citations": [],
            "grounded": False,
            **result_metadata,
        }

    prompt = (
        prompts.EXTERNAL_SEARCH_PROMPT
        if external_route
        else prompts.FALLBACK_PROMPT
    )
    prompt_name = (
        "ycs.ask.rag.external_search" if external_route else "ycs.ask.rag.fallback_answer"
    )
    chain = resolve_prompt(prompt, prompt_name) | llm
    prompt_values = {
        "question": state["question"],
        "web_context": web_context_text,
        "history": messages.history_to_messages(
            state.get("conversation_history"),
        ),
    }
    if not external_route:
        prompt_values["soft_evidence"] = soft_evidence_text
    try:
        domains.settings.llm_counter.service.set_node(node = "fallback_answer")
        async def invoke() -> object:
            started_at = time.monotonic()
            try:
                response = await asyncio.wait_for(
                    chain.ainvoke(prompt_values),
                    timeout=params.FALLBACK_TIMEOUT_S,
                )
            except Exception as error:
                record_llm_failure(
                    error,
                    duration_s=time.monotonic() - started_at,
                )
                raise
            await capture_llm_usage(
                response,
                duration_s=time.monotonic() - started_at,
            )
            return response

        response = await domains.settings.chat.service.resilient_ainvoke(
            invoke,
            attempts=2,
            wait_base_s=domains.ycs.ask.ai.params.RETRY.wait_base_s,
            max_wait_s=domains.ycs.ask.ai.params.RETRY.max_wait_s,
            retry_if=domains.ycs.ask.ai.domain.is_transient_model_error,
        )
        return {
            "generation": messages.strip_think_tags(response.content),
            "citations":  external_citations if external_route else related_citations,
            "grounded":   False,
            **result_metadata,
        }
    except asyncio.TimeoutError:
        return {
            # "Error generating answer:" is the prefix the web client reads as a failed turn (see the generate node).
            "generation": (
                "Error generating answer: no direct evidence for your question was found in the indexed "
                "transcripts, and the fallback answer did not respond within "
                f"{int(params.FALLBACK_TIMEOUT_S)}s. Please retry."
            ),
            "citations": external_citations if external_route else related_citations,
            "grounded":  False,
            **result_metadata,
        }
    except Exception as e:
        return {
            "generation": (
                "Error generating answer: no direct evidence for your question was found in the indexed "
                "transcripts, and the fallback answer failed: "
                f"`{type(e).__name__}: {e}`. Please retry."
            ),
            "citations": external_citations if external_route else related_citations,
            "grounded":  False,
            **result_metadata,
        }
