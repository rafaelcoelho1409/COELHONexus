"""Shared YCS Ask fallback answer generation for the graph and entrypoints."""

from __future__ import annotations
import domains, infra
from . import params
from .. import domain
from ...... import agents, prompts, tools

import asyncio
import time

from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage


def _format_soft_evidence(docs: list[Document]) -> str:
    """Render up to `params.FALLBACK_SOFT_EVIDENCE_FOR_PROMPT` docs as a single
    delimited block suitable for the prompt's `{soft_evidence}` slot.
    Returns a "(no candidate matches)" sentinel string when there
    were zero retrievals — keeps the prompt structure stable for
    the LLM (always has SOMETHING in that slot)."""
    slice_ = (docs or [])[: params.FALLBACK_SOFT_EVIDENCE_FOR_PROMPT]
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
            f"[Video: {meta.get('title', 'Unknown')}] ({meta.get('webpage_url', '')})"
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
        out.append(
            {
                "video_id": video_id,
                "title": meta.get("title", ""),
                "channel": meta.get("channel", ""),
                "url": meta.get("webpage_url", ""),
                "source": meta.get("source", ""),
                "snippet": (getattr(doc, "page_content", "") or "")[:220].strip(),
            }
        )
        if len(out) >= params.FALLBACK_RELATED_CITATIONS_CAP:
            break
    return out


def _last_assistant_message(result: object) -> AIMessage | None:
    """Return the final assistant response after the current user message."""
    messages = result.get("messages") if isinstance(result, dict) else None
    if not isinstance(messages, list):
        return None
    last_human_index = next(
        (
            index
            for index in range(len(messages) - 1, -1, -1)
            if isinstance(messages[index], HumanMessage)
        ),
        -1,
    )
    for message in reversed(messages[last_human_index + 1 :]):
        if isinstance(message, AIMessage) and not message.tool_calls:
            return message
    return None


@infra.opentelemetry.service.node_tracer(
    prefix="coelhonexus.ycs.ask",
    workflow="coelhonexus.ycs.ask",
    stage="ask",
    span_prefix="coelhonexus.ycs.ask.node",
    state_attrs=lambda state: {
        "thread_id": state.get("thread_id") or "",
        "question.chars": len(state.get("question") or ""),
    },
)("fallback_answer")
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
    soft_evidence_docs = domains.ycs.ask.ai.evidence.domain.documents_from_state(
        state.get("pre_grade_documents")
    )
    soft_evidence_text = _format_soft_evidence(soft_evidence_docs)
    related_citations = _related_citations(soft_evidence_docs)
    external_route = state.get("route") == "external_search"
    search_result = (
        {
            "status": state.get("external_search_status") or "failed",
            "context": state.get("external_search_context") or "",
            "citations": state.get("external_search_citations") or [],
        }
        if external_route
        else await tools.web_search.service.search_web_detailed(
            state["question"],
            session_id=state.get("thread_id"),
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

    system_prompt = (
        prompts.ask.external_search.prompts.get_system_prompt()
        if external_route
        else prompts.ask.fallback_answer.prompts.get_system_prompt()
    )
    if external_route:
        user_content = (
            f"Question: {state['question']}\n\n"
            f"External search results:\n{web_context_text}\n\n"
            "Answer only from these results and cite supported claims."
        )
    else:
        user_content = (
            f"Question: {state['question']}\n\n"
            "Soft evidence (closest retriever matches — NOT graded as "
            "directly relevant; use as topical hints only):\n"
            f"{soft_evidence_text}\n\n"
            "Web search results (EXTERNAL — not from the indexed videos; "
            "used for this corpus gap or because the question explicitly "
            "asks for online information):\n"
            f"{web_context_text}\n\n"
            "Answer per the system rules."
        )
    prompt_messages = [
        *domain.history_to_messages(state.get("conversation_history")),
        HumanMessage(content=user_content),
    ]
    try:
        domains.settings.llm_counter.service.set_node(node="fallback_answer")
        answer_agent = agents.ask.fallback_answer.agent.answerer(
            llm,
            system_prompt=system_prompt,
            external_search=external_route,
        )
        agent_payload = {"messages": prompt_messages, "files": {}}
        generation_attributes = (
            domains.settings.observability.service.langfuse_generation_attributes()
        )
        invocation_config = (
            {"metadata": generation_attributes} if generation_attributes else None
        )

        async def invoke() -> object:
            started_at = time.monotonic()
            try:
                result = await asyncio.wait_for(
                    answer_agent.ainvoke(agent_payload, config=invocation_config),
                    timeout=params.FALLBACK_TIMEOUT_S,
                )
            except Exception as error:
                agents.service.record_llm_failure(
                    error,
                    duration_s=time.monotonic() - started_at,
                )
                raise
            response = _last_assistant_message(result)
            if response is None:
                raise ValueError(
                    "the YCS Ask fallback agent returned no assistant message"
                )
            await agents.service.capture_llm_usage(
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
            "generation": domain.strip_think_tags(response.content),
            "citations": external_citations if external_route else related_citations,
            "grounded": False,
            **result_metadata,
        }
    except TimeoutError:
        return {
            # "Error generating answer:" is the prefix the web client reads as a failed turn (see the generate node).
            "generation": (
                "Error generating answer: no direct evidence for your question was found in the indexed "
                "transcripts, and the fallback answer did not respond within "
                f"{int(params.FALLBACK_TIMEOUT_S)}s. Please retry."
            ),
            "citations": external_citations if external_route else related_citations,
            "grounded": False,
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
            "grounded": False,
            **result_metadata,
        }
