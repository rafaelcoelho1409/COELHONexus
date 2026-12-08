"""Pure YCS retrieval normalization, ranking, fusion, and evidence helpers.

Functional Core (`docs/CODE-CONVENTIONS.md` §4): no I/O, no async. The
retrieval service uses these to fuse the three source rankings before reranking."""

from __future__ import annotations
from . import params, schemas

import json
import math
import re
import unicodedata
from typing import Any

from langchain_core.documents import Document


def entity_tokens(value: str) -> list[str]:
    """Return normalized, non-generic tokens useful for graph entity lookup."""
    normalized = unicodedata.normalize("NFKD", str(value or "").casefold())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return [
        token
        for token in re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
        if token not in params.ENTITY_GENERIC_TERMS and len(token) > 1
    ]


def query_excerpt(
    text: str,
    query: str,
    *,
    max_chars: int = params.MAX_QUERY_EXCERPT_CHARS,
) -> tuple[str, int, int]:
    """Choose a bounded transcript window containing the most query terms."""
    if len(text) <= max_chars:
        return text, 0, len(text)

    terms = {
        token.casefold()
        for token in re.findall(r"[^\W_]+", str(query or ""), flags=re.UNICODE)
        if len(token) >= 3 and token.casefold() not in params.ENTITY_GENERIC_TERMS
    }
    if not terms:
        return text[:max_chars], 0, min(len(text), max_chars)

    matches = [
        match.start()
        for match in re.finditer(r"[^\W_]+", text, flags=re.UNICODE)
        if match.group(0).casefold() in terms
    ]
    if not matches:
        return text[:max_chars], 0, min(len(text), max_chars)

    half = max_chars // 2
    best_start = 0
    best_score = -1
    for position in matches:
        start = max(0, min(len(text) - max_chars, position - half))
        end = min(len(text), start + max_chars)
        window_terms = {
            match.group(0).casefold()
            for match in re.finditer(r"[^\W_]+", text[start:end], flags=re.UNICODE)
        }
        score = len(window_terms & terms)
        if score > best_score:
            best_score = score
            best_start = start
    end = min(len(text), best_start + max_chars)
    return text[best_start:end], best_start, end


def _normalize_entity_token(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "").casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def relevant_entity_hints(query: str, known_entities: list[str]) -> list[str]:
    """Keep graph-name hints with lexical overlap and preserve their source spelling."""
    query_tokens = set(entity_tokens(query))
    if not query_tokens:
        return []

    scored: list[tuple[tuple[int, float, int], str]] = []
    seen: set[str] = set()
    normalized_query = " ".join(entity_tokens(query))
    for name in known_entities:
        cleaned = " ".join(str(name or "").split())
        key = cleaned.casefold()
        if not cleaned or key in seen:
            continue
        seen.add(key)
        tokens = set(entity_tokens(cleaned))
        overlap = tokens & query_tokens
        if not overlap:
            continue
        normalized_name = " ".join(entity_tokens(cleaned))
        exact_phrase = int(
            bool(normalized_name and normalized_name in normalized_query)
        )
        scored.append(
            ((exact_phrase, len(overlap) / max(len(tokens), 1), len(overlap)), cleaned)
        )

    scored.sort(key=lambda item: item[0], reverse=True)
    return [name for _, name in scored[: params.MAX_RELEVANT_ENTITY_HINTS]]


def clean_extracted_entities(values: Any, query: str) -> list[str]:
    """Strip malformed model control text and generic query vocabulary."""
    if not isinstance(values, (list, tuple)):
        return []
    query_tokens = set(entity_tokens(query))
    if not query_tokens:
        return []
    cleaned_entities: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = re.sub(r"<\|[^>]*>|<[^>]*\|>", " ", str(value or ""))
        cleaned = " ".join(cleaned.split()).strip(" \t\r\n.,;:!?()[]{}\"'")
        tokens = entity_tokens(cleaned)
        if not tokens:
            continue
        kept = [
            token
            for token in re.findall(r"[^\W_]+", cleaned, flags=re.UNICODE)
            if _normalize_entity_token(token) not in params.ENTITY_GENERIC_TERMS
            and len(token) > 1
        ]
        candidate = " ".join(kept)
        key = candidate.casefold()
        if (
            not candidate
            or len(candidate) < 3
            or key in seen
            or not (set(entity_tokens(candidate)) & query_tokens)
        ):
            continue
        seen.add(key)
        cleaned_entities.append(candidate[: params.MAX_ENTITY_NAME_CHARS])
        if len(cleaned_entities) >= params.MAX_EXTRACTED_ENTITIES:
            break
    return cleaned_entities


def entity_values_from_result(result: Any) -> list[str] | None:
    """Read supported structured and raw entity-extractor response shapes."""
    if isinstance(result, schemas.ExtractedEntities):
        return result.entities
    if isinstance(result, list):
        if all(isinstance(value, str) for value in result):
            return result
        text_parts = [
            part if isinstance(part, str) else part.get("text", "")
            for part in result
            if isinstance(part, str)
            or (isinstance(part, dict) and isinstance(part.get("text"), str))
        ]
        return entity_values_from_result("\n".join(text_parts)) if text_parts else None
    if isinstance(result, tuple):
        return list(result) if all(isinstance(value, str) for value in result) else None
    if isinstance(result, dict):
        if "entities" in result:
            values = result.get("entities")
            return (
                list(values)
                if isinstance(values, (list, tuple))
                and all(isinstance(value, str) for value in values)
                else None
            )
        for key in ("parsed", "structured_response"):
            value = result.get(key)
            if value is not None:
                parsed = entity_values_from_result(value)
                if parsed is not None:
                    return parsed
        raw = result.get("raw")
        if raw is not None:
            return entity_values_from_result(getattr(raw, "content", None))
        return None
    if isinstance(result, str):
        content = result.strip()
        if content.startswith("```"):
            content = re.sub(
                r"^```(?:json)?\s*|\s*```$",
                "",
                content,
                flags=re.IGNORECASE,
            )
        try:
            return entity_values_from_result(json.loads(content))
        except json.JSONDecodeError:
            return None
    return None


def asks_for_corpus_wide_coverage(query: str) -> bool:
    """Identify requests whose wording requires evidence across videos."""
    normalized = " ".join(str(query or "").casefold().split())
    return any(phrase in normalized for phrase in params.CORPUS_WIDE_QUERY_PHRASES)


def asks_for_channel_comparison(query: str) -> bool:
    """Identify questions that need evidence represented from each channel."""
    normalized = " ".join(str(query or "").casefold().split())
    return any(
        phrase in normalized for phrase in params.CHANNEL_COMPARISON_QUERY_PHRASES
    )


def diversity_candidate_pool(
    documents: list[Document],
    *,
    limit: int,
    channel_first: bool = False,
) -> list[Document]:
    """Prefer channel coverage, then video coverage, before filling slots."""
    if channel_first:
        first_per_channel: list[Document] = []
        seen_channels: set[str] = set()
        for document in documents:
            metadata = getattr(document, "metadata", None) or {}
            channel_id = str(
                metadata.get("channel_id") or metadata.get("channel") or ""
            ).casefold()
            if channel_id and channel_id not in seen_channels:
                seen_channels.add(channel_id)
                first_per_channel.append(document)

        selected_objects = {id(document) for document in first_per_channel}
        seen_videos = {
            str(
                (getattr(document, "metadata", None) or {}).get("parent_video_id")
                or (getattr(document, "metadata", None) or {}).get("video_id")
                or document.id
                or ""
            )
            for document in first_per_channel
        }
        unique_video: list[Document] = []
        repeated_video: list[Document] = []
        for document in documents:
            if id(document) in selected_objects:
                continue
            metadata = getattr(document, "metadata", None) or {}
            video_id = str(
                metadata.get("parent_video_id")
                or metadata.get("video_id")
                or document.id
                or ""
            )
            if not video_id or video_id not in seen_videos:
                unique_video.append(document)
                if video_id:
                    seen_videos.add(video_id)
            else:
                repeated_video.append(document)
        return (first_per_channel + unique_video + repeated_video)[: max(0, int(limit))]

    unique_video: list[Document] = []
    repeated_video: list[Document] = []
    seen: set[str] = set()
    for document in documents:
        metadata = getattr(document, "metadata", None) or {}
        video_id = str(
            metadata.get("parent_video_id")
            or metadata.get("video_id")
            or document.id
            or ""
        )
        if not video_id or video_id not in seen:
            unique_video.append(document)
            if video_id:
                seen.add(video_id)
        else:
            repeated_video.append(document)
    return (unique_video + repeated_video)[: max(0, int(limit))]


def diversify_video_evidence(
    documents: list[Document],
    limit: int,
    *,
    channel_first: bool = False,
) -> list[Document]:
    """Prioritize channel coverage when requested, then unique videos."""
    return diversity_candidate_pool(documents, limit=limit, channel_first=channel_first)


def reserve_query_candidates(
    ranked_documents: list[Document],
    documents_by_query: dict[str, list[Document]],
    queries: list[str],
    *,
    depth: int,
    limit: int,
) -> list[Document]:
    """Reserve a small ranked head from each query facet before reranking."""
    selected: list[Document] = []
    seen: set[str] = set()

    def add(document: Document) -> None:
        key = _identity(document) or str(document.id or document.page_content[:200])
        if key and key not in seen:
            seen.add(key)
            selected.append(document)

    for rank in range(max(0, int(depth))):
        for query in queries:
            facet = documents_by_query.get(query) or []
            if rank < len(facet):
                add(facet[rank])
                if len(selected) >= limit:
                    return selected[:limit]
    for document in ranked_documents:
        add(document)
        if len(selected) >= limit:
            break
    return selected[:limit]


def query_variants(query: str, extra_queries: list[str] | None) -> list[str]:
    """Return the primary query and unique planned variants in stable order."""
    queries = [query]
    seen = {query.casefold()}
    for extra in extra_queries or []:
        cleaned = (extra or "").strip()
        if cleaned and cleaned.casefold() not in seen:
            seen.add(cleaned.casefold())
            queries.append(cleaned)
    return queries


def arm_group(task_name: str) -> str:
    """Collapse per-variant source names to their circuit-breaker arm."""
    if task_name.startswith("qdrant"):
        return "qdrant"
    if task_name.startswith("es") or task_name == "elasticsearch":
        return "es"
    if task_name.startswith("neo4j"):
        return "neo4j"
    return task_name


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
                    value
                    for value in values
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
        for rank, document in enumerate(ranked, start=1):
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
        key=lambda pair: (-pair[1]["score"], pair[0]),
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
        documents.append(
            Document(
                page_content=document.page_content,
                metadata=metadata,
                id=document.id,
            )
        )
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
