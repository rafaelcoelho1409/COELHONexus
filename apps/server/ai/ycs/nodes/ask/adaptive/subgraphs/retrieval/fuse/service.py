"""Fuse transcript source rankings and retain pre-grade evidence."""

from __future__ import annotations
import domains
from . import params

from langchain_core.documents import Document


def _merge_pre_grade(
    existing: list[Document] | None,
    fresh: list[Document],
) -> list[Document]:
    """Concatenate the prior rounds' pre-grade pool with this round's
    fresh retrieval. Dedup key = `(video_id or webpage_url, content
    prefix)` so the same video chunk doesn't surface multiple times
    when both Qdrant and Neo4j happen to return overlapping segments.
    Order-preserving — earlier rounds rank first, latest round fills
    the tail (the rewriter's refined query lands last and shouldn't
    displace round 1's broader matches when the corpus is sparse)."""
    seen: set[tuple[str, str]] = set()
    out: list[Document] = []
    for doc in (existing or []) + (fresh or []):
        meta = getattr(doc, "metadata", None) or {}
        key = (
            meta.get("video_id") or meta.get("webpage_url") or "",
            (doc.page_content or "")[:80],
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(doc)
        if len(out) >= params.PRE_GRADE_DOCUMENTS_CAP:
            break
    return out


def fuse_sources(state: dict) -> dict:
    """Fuse source-node results for the adaptive retrieval subgraph."""
    planned_queries = (
        state.get("retrieval_queries")
        or state.get("queries")
        or [state.get("question", "")]
    )
    query = str(
        state.get("search_query") or planned_queries[0] or state.get("question") or ""
    )[: domains.ycs.ask.ai.retriever.params.MAX_QUERY_CHARS]
    extra = [
        str(item)[: domains.ycs.ask.ai.retriever.params.MAX_QUERY_CHARS]
        for item in planned_queries[1:]
    ]
    source_results = {
        "elasticsearch": state.get("elasticsearch_results") or {},
        "qdrant": state.get("qdrant_results") or {},
        "neo4j": state.get("neo4j_results") or {},
    }
    documents, arm_status, documents_by_query = (
        domains.ycs.ask.ai.retriever.service.fuse_source_results(
            query,
            extra,
            source_results,
            scope_query=str(state.get("question") or query),
        )
    )
    update = _finalize_retrieval(
        state,
        documents,
        arm_status,
        documents_by_query,
    )
    # Do not retain each source's full candidate matrix in the root
    # checkpointer; only the fused/graded pool and Deep facet previews persist.
    update.update(
        elasticsearch_results={},
        qdrant_results={},
        neo4j_results={},
    )
    return update


def _finalize_retrieval(
    state: dict,
    documents: list[Document],
    arm_status: dict[str, str],
    documents_by_query: dict[str, list[Document]],
) -> dict:
    planned_queries = (
        state.get("retrieval_queries")
        or state.get("queries")
        or [state.get("question", "")]
    )
    skipped = set(state.get("skipped_arms") or [])
    streaks = dict(state.get("arm_empty_streaks") or {})
    for arm, status in (arm_status or {}).items():
        if arm == "qdrant" or arm in skipped:
            continue
        if status == "failed" or (status == "empty" and streaks.get(arm, 0) + 1 >= 2):
            skipped.add(arm)
            if status != "failed":
                streaks.pop(arm, None)
        elif status == "empty":
            streaks[arm] = streaks.get(arm, 0) + 1
        elif status == "ok":
            streaks.pop(arm, None)
    source_labels = {
        "elasticsearch": "elasticsearch",
        "qdrant": "qdrant_hybrid",
        "qdrant_hybrid": "qdrant_hybrid",
        "neo4j": "neo4j_graph",
        "neo4j_graph": "neo4j_graph",
    }
    sources: set[str] = set()
    for document in documents:
        metadata = getattr(document, "metadata", None) or {}
        matched_sources = metadata.get("matched_sources") or []
        if not isinstance(matched_sources, (list, tuple, set)):
            matched_sources = []
        document_sources = [*matched_sources, metadata.get("source", "unknown")]
        for source in document_sources:
            normalized = str(source or "unknown").casefold()
            if normalized.startswith("elasticsearch"):
                normalized = "elasticsearch"
            elif normalized.startswith("qdrant"):
                normalized = "qdrant_hybrid"
            elif normalized.startswith("neo4j"):
                normalized = "neo4j_graph"
            sources.add(source_labels.get(normalized, normalized))
    ordered_sources = sorted(sources)
    retrieval_statuses = dict(state.get("retrieval_statuses") or {})
    for arm, status in (arm_status or {}).items():
        # A breaker skip is an action taken because of an earlier result;
        # preserve that result so the trace still explains why this arm stopped.
        if status == "skipped" and retrieval_statuses.get(arm) not in (None, "skipped"):
            continue
        retrieval_statuses[arm] = status
    web_result = state.get("web_search_result") or {}
    web_status = str(web_result.get("status") or "")
    if web_status:
        retrieval_statuses["web_search"] = web_status
    domains.ycs.ask.ai.service.record_retrieved_docs(
        route=str(state.get("route") or "unknown"),
        mode=str(state.get("mode") or "standard"),
        count=len(documents),
    )
    merged_pre_grade = _merge_pre_grade(
        state.get("pre_grade_documents"),
        documents,
    )
    update = {
        "documents": documents,
        "pre_grade_documents": merged_pre_grade,
        "retrieval_sources": ordered_sources,
        "retrieval_statuses": retrieval_statuses,
        "skipped_arms": sorted(skipped),
        "arm_empty_streaks": streaks,
    }
    if str(state.get("mode") or "").casefold() == "deep":
        sub_results = []
        searched_queries = {str(item) for item in planned_queries}
        for sub_question in state.get("sub_questions") or []:
            # Only report facets that this retrieval pass actually searched.
            # A coverage retry replaces `queries` with rewritten terms; it
            # must not overwrite the original facet cards with false empties.
            if str(sub_question) not in searched_queries:
                continue
            matches = documents_by_query.get(str(sub_question), [])
            if matches:
                evidence_lines = []
                for document in matches[:2]:
                    metadata = getattr(document, "metadata", None) or {}
                    title = str(metadata.get("title") or "Untitled video").strip()
                    excerpt = " ".join(
                        (getattr(document, "page_content", "") or "").split()
                    )
                    if excerpt:
                        evidence_lines.append(f"{title}: {excerpt[:260]}")
                answer = "\n".join(evidence_lines) or (
                    "Transcript passages were retrieved for this facet."
                )
                error_kind = ""
            else:
                answer = "No transcript passages were retrieved for this facet."
                error_kind = "no_docs"
            sub_results.append(
                {
                    "sub_question": str(sub_question),
                    "answer": answer,
                    "error_kind": error_kind,
                }
            )
        if sub_results:
            update["sub_results"] = sub_results
    return update
