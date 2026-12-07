"""YCS Deep-mode synthesis over planned, relevance-graded transcript evidence."""
from __future__ import annotations
import domains
from domains.ycs.ask.observability.service import traced
from . import prompts
from ... import params, state
from .... import domain, service

import asyncio


@traced("rag.synthesize")
async def synthesize(state: state.AdaptiveRAGState, llm) -> dict:
    """Synthesize the planned transcript facets into one grounded answer."""
    parts: list[str] = []
    planned_graph = state.get("queries") is not None
    sub_results = [] if planned_graph else (state.get("sub_results") or [])
    for i, sr in enumerate(sub_results, 1):
        err = sr.get("error_kind") or ""
        if err:
            ans = f"[FAILED — {err}] {sr.get('answer') or '(no answer)'}"
        else:
            ans = sr.get("answer", "")
        parts.append(
            f"### Sub-question {i}: {sr['sub_question']}\n"
            f"**Transcript evidence:** {ans}\n"
            f"**Evidence retrieved:** {bool(sr.get('citations'))}\n"
            f"**Sources:** {', '.join(sr.get('retrieval_sources', []))}"
        )
    n_sub = len(sub_results)
    n_fail = sum(1 for sr in sub_results if sr.get("error_kind"))
    if n_fail:
        parts.append(
            f"\n_\u26a0 {n_fail}/{n_sub} sub-questions failed — flag "
            f"the gap(s) explicitly in the synthesis; don't paper over "
            f"them. The critic reads this too._"
        )
    if planned_graph or not sub_results:
        planned_questions = state.get("sub_questions") or []
        if planned_questions:
            parts.append(
                "Planned research facets:\n"
                + "\n".join(f"- {question}" for question in planned_questions)
            )
        parts.append(
            "The passages below were retrieved across the planned facets and "
            "kept by the transcript evidence grader. Treat them as pooled "
            "evidence; do not assign a passage to a facet unless its content "
            "supports that reading."
        )
        for document in (state.get("documents") or [])[
            :params.SYNTHESIS_MAX_EVIDENCE_DOCUMENTS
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
                    f"{source}\n{excerpt[:params.SYNTHESIS_MAX_EVIDENCE_CHARS]}"
                )
    sub_results_text = "\n\n".join(parts) or "No graded transcript passages were available."

    chain = service.resolve_prompt(prompts.SYNTHESIZE_PROMPT, "ycs.ask.rag.synthesize") | llm
    try:
        domains.settings.llm_counter.service.set_node(node = "synthesize")
        response = await service.resilient_ainvoke(
            chain,
            {
                "question":       state["question"],
                "research_plan":  state.get("research_plan", ""),
                "sub_results":    sub_results_text,
                "history":        domain.history_to_messages(
                    state.get("conversation_history"),
                ),
            },
            operation = "synthesize",
            timeout_s = params.SYNTHESIZE_TIMEOUT_S,
        )
        generation = domain.strip_think_tags(response.content)
    except asyncio.TimeoutError:
        generation = (
            f"Synthesis didn't complete within {int(params.SYNTHESIZE_TIMEOUT_S)}s — "
            f"the long-context model on the rotator pool is hung. "
            f"Please retry."
        )
    except Exception as e:
        generation = f"Synthesis error: {e}"

    seen_videos: set[str] = set()
    merged_citations: list[dict] = []
    all_sources: set[str] = set(state.get("retrieval_sources") or [])
    for sr in sub_results:
        for cit in sr.get("citations", []):
            vid = cit.get("video_id", "")
            if vid and vid not in seen_videos:
                seen_videos.add(vid)
                merged_citations.append(cit)
        for src in sr.get("retrieval_sources", []):
            all_sources.add(src)
    return {
        "generation":        generation,
        "citations":         merged_citations,
        "retrieval_sources": list(all_sources),
    }
