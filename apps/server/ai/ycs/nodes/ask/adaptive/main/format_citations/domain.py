"""YCS video citation projection from transcript retrieval state."""

from __future__ import annotations
import domains
from . import params

import re


async def format_citations(state: dict) -> dict:
    return _format_structured_citations(state)


def format_evidence_citations(documents: list) -> list[dict]:
    """Build deduplicated video cards for retrieved transcript passages."""
    citations: list[dict] = []
    seen_videos: set[str] = set()
    for document in documents:
        metadata = getattr(document, "metadata", None) or {}
        raw_video_id = str(metadata.get("video_id") or "")
        video_id = str(
            metadata.get("parent_video_id")
            or domains.ycs.ingestion.source.domain.parent_video_id(raw_video_id)
        )
        if not video_id or video_id in seen_videos:
            continue
        seen_videos.add(video_id)
        citations.append(
            {
                "video_id": video_id,
                "title": metadata.get("title", ""),
                "channel": metadata.get("channel", ""),
                "url": metadata.get("webpage_url", ""),
                "source": metadata.get("source", ""),
                "snippet": _citation_snippet(document)[: params.CITE_SNIPPET_CHAR_CAP],
                "matched_sources": domains.ycs.ask.ai.evidence.domain.retrieval_sources(
                    document
                ),
            }
        )
    return citations


def _citation_snippet(document) -> str:
    content = str(getattr(document, "page_content", "") or "")
    marker = "Transcript evidence:"
    if marker in content:
        content = content.split(marker, 1)[1].strip()
    return content[:220].strip()


def _format_structured_citations(state: dict) -> dict:
    evidence_domain = domains.ycs.ask.ai.evidence.domain
    requested_order = list(
        dict.fromkeys(str(item) for item in state.get("evidence_ids") or [])
    )
    requested = set(requested_order)
    documents = evidence_domain.documents_from_state(state.get("documents"))
    pre_grade_documents = evidence_domain.documents_from_state(
        state.get("pre_grade_documents")
    )
    if state.get("generation_used_pre_grade_candidates"):
        documents = [
            document
            for document in (pre_grade_documents or documents)
            if evidence_domain.evidence_id(document) in requested
        ]
    selected = [
        item
        for item in documents
        if (
            state.get("grounded") is True
            and evidence_domain.evidence_id(item) in requested
        )
    ]
    video_citations: list[dict] = []
    seen_videos: set[str] = set()
    citation_by_video: dict[str, dict] = {}
    title_by_evidence_id: dict[str, str] = {}
    video_by_evidence_id: dict[str, str] = {}
    for document in selected:
        metadata = getattr(document, "metadata", None) or {}
        item_id = domains.ycs.ask.ai.evidence.domain.evidence_id(document)
        raw_video_id = str(metadata.get("video_id") or "")
        video_id = str(
            metadata.get("parent_video_id")
            or domains.ycs.ingestion.source.domain.parent_video_id(raw_video_id)
        )
        title_by_evidence_id[item_id] = str(metadata.get("title") or "")
        video_by_evidence_id[item_id] = video_id
        if not video_id:
            continue
        matched_sources = domains.ycs.ask.ai.evidence.domain.retrieval_sources(document)
        if video_id in seen_videos:
            existing = citation_by_video[video_id]
            existing["matched_sources"] = sorted(
                set(existing.get("matched_sources") or []) | set(matched_sources)
            )
            continue
        seen_videos.add(video_id)
        citation = {
            "video_id": video_id,
            "title": metadata.get("title", ""),
            "channel": metadata.get("channel", ""),
            "url": metadata.get("webpage_url", ""),
            "source": metadata.get("source", ""),
            "snippet": _citation_snippet(document),
            "matched_sources": matched_sources,
        }
        citation_by_video[video_id] = citation
        video_citations.append(citation)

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
        citation_video_id = str(citation.get("video_id") or "")
        if citation_video_id:
            canonical_video_id = domains.ycs.ingestion.source.domain.parent_video_id(
                citation_video_id
            )
            if canonical_video_id != citation_video_id:
                citation = {**citation, "video_id": canonical_video_id}
        source_key = str(
            citation.get("video_id")
            or citation.get("url")
            or citation.get("title")
            or ""
        )
        if not source_key or source_key in seen_sources:
            continue
        seen_sources.add(source_key)
        citations.append(citation)

    def render_video_references(match: re.Match[str]) -> str:
        raw_markers = match.group(0)
        trailing_space = re.search(r"[ \t]*$", raw_markers)
        suffix = trailing_space.group(0) if trailing_space else ""
        marker_text = raw_markers[: -len(suffix)] if suffix else raw_markers
        ids: list[str] = []
        for marker in re.findall(r"\[\[([^\]\n]{1,200})\]\]", marker_text):
            ids.extend(item.strip() for item in marker.split(","))

        titles_by_video: dict[str, str] = {}
        for item_id in ids:
            video_id = video_by_evidence_id.get(item_id, "")
            if not video_id:
                continue
            title = title_by_evidence_id.get(item_id, "")
            if title and not titles_by_video.get(video_id):
                titles_by_video[video_id] = title
            else:
                titles_by_video.setdefault(video_id, title)

        titles = [title or "this video" for title in titles_by_video.values()]
        rendered = (
            " " + " ".join(f"[Video: {title}]" for title in titles) if titles else ""
        )
        return rendered + suffix

    answer = re.sub(
        r"(?:\[\[[^\]\n]{1,200}\]\][ \t]*)+",
        render_video_references,
        str(state.get("generation") or ""),
    ).strip()
    if state.get("generation_error_type"):
        return {
            "generation": answer
            or (
                "Error generating answer: the configured language model could not "
                "complete this response. Please retry."
            ),
            "citations": [],
            "evidence_ids": [],
        }

    is_external_search = (
        state.get("route") == "external_search"
        or state.get("intent") == "external_search"
    )
    if (
        not is_external_search
        and state.get("grounded") is True
        and answer
        and not video_citations
    ):
        answer = (
            "I could not verify a direct answer from the retrieved video transcripts "
            "because no video citation could be produced."
        )
        citations = []
        selected = []
    if not is_external_search and state.get("grounded") is not True:
        if state.get("generation_claims"):
            answer = "I could not verify a direct answer from the retrieved video transcripts."
        elif answer:
            normalized_answer = answer.casefold()
            has_disclosure = any(
                phrase in normalized_answer
                for phrase in (
                    "could not verify",
                    "couldn't verify",
                    "no indexed transcript evidence",
                    "did not find direct transcript evidence",
                    "didn't find direct transcript evidence",
                    "not transcript-grounded",
                )
            )
            if not has_disclosure:
                answer = (
                    "I could not verify this response against the indexed video transcripts. "
                    "The videos shown are related search matches, not verified support for every point."
                    f"\n\n{answer}"
                )
    if state.get("grounded") is True and citations:
        corpus_wide = domains.ycs.ask.ai.retriever.domain.asks_for_corpus_wide_coverage(
            str(state.get("question") or "")
        )
        if corpus_wide:
            scope_documents = [
                *documents,
                *pre_grade_documents,
            ]
            graph_scope_video_count = max(
                (
                    int(item.metadata.get("graph_scope_video_count") or 0)
                    for item in scope_documents
                    if isinstance(getattr(item, "metadata", None), dict)
                ),
                default=0,
            )
            cited_video_count = len(seen_videos)
            answer += (
                f"\n\nCoverage note: cited evidence supports these claims from "
                f"{cited_video_count} distinct videos. Treat this as a retrieved sample, "
                "not an exhaustive frequency ranking."
            )
            if graph_scope_video_count and cited_video_count < graph_scope_video_count:
                answer += (
                    f" The indexed Neo4j graph scope contains {graph_scope_video_count} videos, "
                    "so the cited evidence does not cover that full scope."
                )
        elif state.get("retrieval_coverage") in {"partial", "insufficient"}:
            answer += (
                "\n\nThe retrieved transcript evidence covers only part of this question; "
                "these supported points may not be exhaustive."
            )
        elif state.get("retrieval_coverage") == "unknown" or state.get(
            "grading_error_type"
        ):
            answer += (
                "\n\nThe answer claims were checked against their cited video passages, "
                "but evidence coverage could not be assessed, so this summary may be incomplete."
            )
    return {
        "generation": answer,
        "citations": citations,
        "evidence_ids": [
            item
            for item in requested_order
            if any(
                domains.ycs.ask.ai.evidence.domain.evidence_id(document) == item
                for document in selected
            )
        ],
    }
