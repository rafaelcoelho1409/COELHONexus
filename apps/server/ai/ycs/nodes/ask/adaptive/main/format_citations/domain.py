"""YCS video citation projection from transcript retrieval state."""
from __future__ import annotations

import re

import domains
from .. import evidence


async def format_citations(state: dict) -> dict:
    if str(state.get("mode") or "").casefold() in {"fast", "standard", "deep"}:
        return _format_structured_citations(state)
    return await domains.ycs.ask.rag.standard.nodes.cite.node.format_citations(
        state
    )


def _format_structured_citations(state: dict) -> dict:
    documents = list(state.get("documents") or [])
    requested_order = list(dict.fromkeys(
        str(item) for item in state.get("evidence_ids") or []
    ))
    requested = set(requested_order)
    selected = [
        item for item in documents
        if state.get("grounded") is True and evidence.evidence_id(item) in requested
    ]
    video_citations: list[dict] = []
    seen_videos: set[str] = set()
    title_by_evidence_id: dict[str, str] = {}
    for document in selected:
        metadata = getattr(document, "metadata", None) or {}
        item_id = evidence.evidence_id(document)
        title_by_evidence_id[item_id] = str(metadata.get("title") or "this video")
        video_id = str(metadata.get("video_id") or "")
        if not video_id or video_id in seen_videos:
            continue
        seen_videos.add(video_id)
        video_citations.append({
            "video_id": video_id,
            "title": metadata.get("title", ""),
            "channel": metadata.get("channel", ""),
            "url": metadata.get("webpage_url", ""),
            "source": metadata.get("source", ""),
            "snippet": (getattr(document, "page_content", "") or "")[:220].strip(),
        })

    citations: list[dict] = []
    seen_sources: set[str] = set()
    # A fallback node can intentionally return related-video cards while
    # marking the answer ungrounded. Keep those cards and external citations;
    # grounded answers continue to use only their verified video evidence.
    retained = (
        list(state.get("citations") or [])
        if state.get("grounded") is not True
        else video_citations
    )
    for citation in [*retained, *(state.get("external_search_citations") or [])]:
        if not isinstance(citation, dict):
            continue
        source_key = str(
            citation.get("video_id") or citation.get("url") or citation.get("title") or ""
        )
        if not source_key or source_key in seen_sources:
            continue
        seen_sources.add(source_key)
        citations.append(citation)

    def render_video_reference(match: re.Match[str]) -> str:
        titles = list(dict.fromkeys(
            title_by_evidence_id[item.strip()]
            for item in match.group(1).split(",")
            if item.strip() in title_by_evidence_id
        ))
        return " " + " ".join(f"[Video: {title}]" for title in titles) if titles else ""

    answer = re.sub(
        r"\[\[([^\]\n]{1,200})\]\]",
        render_video_reference,
        str(state.get("generation") or ""),
    ).strip()
    if state.get("grounded") is True and citations:
        if state.get("retrieval_coverage") in {"partial", "insufficient"}:
            answer += (
                "\n\nThe retrieved transcript evidence covers only part of this question; "
                "these supported points may not be exhaustive."
            )
        elif state.get("retrieval_coverage") == "unknown" or state.get("grading_error_type"):
            answer += (
                "\n\nThe answer claims were checked against their cited video passages, "
                "but evidence coverage could not be assessed, so this summary may be incomplete."
            )
    return {
        "generation": answer,
        "citations": citations,
        "evidence_ids": [item for item in requested_order if any(
            evidence.evidence_id(document) == item for document in selected
        )],
    }
