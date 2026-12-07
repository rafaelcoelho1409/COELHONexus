"""ycs/ask/rag/standard/nodes/cite — FORMAT CITATIONS node.

Pure projection — no I/O, no LLM. Walks `state["documents"]`,
deduplicates by `video_id`, builds a `{video_id, title, channel, url,
source, snippet}` row per unique source. The frontend renders these as
clickable cards.
"""
from __future__ import annotations
import domains
from domains.ycs.ask.observability.service import traced
from ... import params, state


@traced("rag.cite")
async def format_citations(state: state.YouTubeRAGState) -> dict:
    """Extract structured citations, deduplicated by parent YouTube video."""
    seen_videos: set[str] = set()
    citations: list[dict] = []
    for doc in state["documents"]:
        meta = doc.metadata
        raw_video_id = str(meta.get("video_id") or "")
        video_id = str(
            meta.get("parent_video_id")
            or domains.ycs.ingestion.domain.parent_video_id(raw_video_id)
        )
        if not video_id or video_id in seen_videos:
            continue
        seen_videos.add(video_id)
        citations.append({
            "video_id": video_id,
            "title":    meta.get("title", ""),
            "channel":  meta.get("channel", ""),
            "url":      meta.get("webpage_url", ""),
            "source":   meta.get("source", ""),
            "snippet":  (doc.page_content or "")[:params.CITE_SNIPPET_CHAR_CAP].strip(),
        })
    return {"citations": citations}
