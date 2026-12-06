"""ycs/ask/retriever — PURE evidence identity, fusion, and dedup helpers.

Functional Core (`docs/CODE-CONVENTIONS.md` §4): no I/O, no async. The
`SmartRetriever` uses these to fuse the three retrieval arms before reranking."""
from __future__ import annotations

import math

from . import params
from langchain_core.documents import Document


def _source_name(document: Document) -> str:
    source = str(document.metadata.get("source") or "unknown")
    if source.startswith("elasticsearch"):
        return "elasticsearch"
    if source.startswith("qdrant"):
        return "qdrant"
    if source.startswith("neo4j"):
        return "neo4j"
    return source


def _identity(document: Document) -> str:
    """Return a stable cross-retriever key for the same YCS evidence.

    ES and Qdrant index the same transcript chunks, identified by video and
    chunk index. Neo4j evidence often has no chunk index, so retain it by
    normalized text and video instead of accidentally collapsing graph
    entities that happen to share an index default.
    """
    metadata = document.metadata
    video_id = str(metadata.get("video_id") or "").strip()
    text = " ".join(document.page_content.split()).casefold()
    chunk_index = metadata.get("chunk_index")
    if video_id and chunk_index is not None and str(chunk_index).strip():
        return f"chunk:{video_id}:{chunk_index}:{text[:100]}"

    if text:
        return f"text:{video_id}:{text}"

    entity_id = str(metadata.get("entity_id") or "").strip()
    return f"entity:{video_id}:{entity_id}" if entity_id else ""


def _backend_scores(document: Document, source: str) -> dict[str, list[float]]:
    scores: dict[str, list[float]] = {}
    existing = document.metadata.get("backend_scores")
    if isinstance(existing, dict):
        for backend, values in existing.items():
            if isinstance(values, list):
                scores[str(backend)] = [
                    value for value in values
                    if isinstance(value, (int, float)) and math.isfinite(value)
                ]

    value = document.metadata.get("score")
    if (
        "rrf_score" not in document.metadata
        and isinstance(value, (int, float))
        and math.isfinite(value)
    ):
        values = scores.setdefault(source, [])
        if value not in values:
            values.append(float(value))
    return scores


def fuse_document_rankings(
    ranked_lists: list[list[Document]],
    *,
    limit: int | None = None,
    list_weights: list[float] | None = None,
    rank_constant: int = 60,
) -> list[Document]:
    """Fuse ranked YCS evidence with weighted RRF, without raw-score mixing.

    A document receives `weight / (rank_constant + rank)` from each list in
    which it appears. The helper also preserves source provenance and raw
    backend scores so later query-facet fusion does not discard diagnostics.
    """
    fused: dict[str, dict] = {}
    k = max(0, int(rank_constant))
    for list_index, ranked in enumerate(ranked_lists):
        weight = 1.0
        if list_weights is not None and list_index < len(list_weights):
            try:
                candidate_weight = float(list_weights[list_index])
                if math.isfinite(candidate_weight) and candidate_weight >= 0:
                    weight = candidate_weight
            except (TypeError, ValueError):
                pass
        if weight == 0:
            continue

        seen_in_list: set[str] = set()
        for rank, document in enumerate(ranked, start = 1):
            identity = _identity(document)
            if not identity or identity in seen_in_list:
                continue
            seen_in_list.add(identity)

            source = _source_name(document)
            matched_sources = {source}
            inherited_sources = document.metadata.get("matched_sources")
            if isinstance(inherited_sources, list):
                matched_sources.update(
                    str(value) for value in inherited_sources if value
                )
            backend_scores = _backend_scores(document, source)
            prior = fused.get(identity)
            if prior is None:
                fused[identity] = {
                    "document": document,
                    "score": weight / (k + rank),
                    "best_rank": (rank, list_index),
                    "matched_sources": matched_sources,
                    "backend_scores": backend_scores,
                }
                continue

            prior["score"] += weight / (k + rank)
            prior["matched_sources"].update(matched_sources)
            for backend, values in backend_scores.items():
                existing = prior["backend_scores"].setdefault(backend, [])
                existing.extend(value for value in values if value not in existing)
            if (rank, list_index) < prior["best_rank"]:
                prior["document"] = document
                prior["best_rank"] = (rank, list_index)

    max_items = (
        params.RRF_MAX_DOCUMENTS
        if limit is None
        else max(1, min(int(limit), params.RRF_MAX_DOCUMENTS))
    )
    ordered = sorted(
        fused.items(),
        key = lambda pair: (-pair[1]["score"], pair[0]),
    )[:max_items]

    documents: list[Document] = []
    for _, value in ordered:
        document = value["document"]
        metadata = dict(document.metadata)
        metadata["score"] = value["score"]
        metadata["rrf_score"] = value["score"]
        metadata["matched_sources"] = sorted(value["matched_sources"])
        metadata["backend_scores"] = {
            backend: scores
            for backend, scores in sorted(value["backend_scores"].items())
        }
        documents.append(Document(
            page_content = document.page_content,
            metadata = metadata,
            id = document.id,
        ))
    return documents


def dedupe_documents(documents: list[Document]) -> list[Document]:
    """Drop duplicate `(video_id, chunk_index, content[:100])` tuples
    while preserving first-encounter order.

    Why a 100-char content prefix in the key: video_id+chunk_index alone
    isn't unique when one arm (Neo4j graph) returns synthetic content
    like `"Dubai (DISCUSSES Cryptocurrency)"` — those don't have
    chunk_indexes. The content prefix disambiguates."""
    seen: set[tuple[str, int | str, str]] = set()
    unique: list[Document] = []
    for doc in documents:
        key = (
            doc.metadata.get("video_id", ""),
            doc.metadata.get("chunk_index", ""),
            doc.page_content[:100],
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(doc)
    return unique
