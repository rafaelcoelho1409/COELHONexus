"""Deterministic ranking and fusion rules for BD retrieval evidence."""

from __future__ import annotations
from . import params

import math
from typing import Any


def _identity(item: dict[str, Any]) -> str:
    """Use the shared passage ID across ES/Qdrant, then stable IDs or text."""
    evidence_id = str(item.get("id") or "").strip()
    prefix, separator, value = evidence_id.partition(":")
    if separator and value and prefix in {"elasticsearch", "qdrant"}:
        # Both indexes are projections of the same versioned passage ID.
        return f"passage:{value}"
    if evidence_id:
        return f"id:{evidence_id}"
    text = " ".join(str(item.get("text") or "").split()).casefold()
    return f"text:{text}" if text else ""


def _backend_scores(item: dict[str, Any], source: str) -> dict[str, list[float]]:
    """Read raw score metadata without treating an earlier RRF score as raw."""
    scores = item.get("backend_scores")
    if isinstance(scores, dict):
        normalized: dict[str, list[float]] = {}
        for name, values in scores.items():
            if isinstance(values, list):
                normalized[str(name)] = [
                    float(value) for value in values if isinstance(value, (int, float))
                ]
            elif isinstance(values, (int, float)):
                normalized[str(name)] = [float(values)]
        return normalized

    raw_score = item.get("backend_score")
    if raw_score is None and not item.get("matched_sources"):
        raw_score = item.get("score")
    if isinstance(raw_score, (int, float)):
        return {source: [float(raw_score)]}
    return {}


def build_rerank_passages(
    evidence: list[dict[str, Any]],
    *,
    char_cap: int,
) -> list[dict[str, Any]]:
    """Build bounded cross-encoder passages from retrieval evidence records."""
    passages = []
    for index, item in enumerate(evidence):
        citation = item.get("citation") or {}
        title = str(citation.get("title") or "").strip()
        text = str(item.get("text") or "").strip()
        passages.append(
            {
                "id": index,
                "text": f"{title}\n{text}"[:char_cap],
            }
        )
    return passages


def apply_rerank_results(
    evidence: list[dict[str, Any]],
    results: list[dict[str, Any]],
    *,
    top_k: int,
) -> list[dict[str, Any]]:
    """Apply cross-encoder scores while retaining evidence outside the ranked head."""
    ordered: list[dict[str, Any]] = []
    seen: set[int] = set()
    for rank, result in enumerate(results[:top_k], start=1):
        try:
            index = int(result["id"])
            score = float(result["score"])
        except (KeyError, TypeError, ValueError):
            continue
        if index < 0 or index >= len(evidence) or index in seen:
            continue
        item = dict(evidence[index])
        item["rerank_score"] = score
        item["rerank_rank"] = rank
        ordered.append(item)
        seen.add(index)

    for index, item in enumerate(evidence):
        if index not in seen:
            ordered.append(dict(item))
    return ordered


def fuse_evidence(
    ranked_lists: list[list[dict[str, Any]]],
    *,
    limit: int | None = None,
    list_weights: list[float] | None = None,
    rank_constant: int | None = None,
) -> list[dict[str, Any]]:
    """Fuse rankings without comparing raw scores from different backends.

    `list_weights` applies a non-negative weight to each ranked list. Missing
    weights default to 1.0, preserving ordinary RRF behavior.
    """
    fused: dict[str, dict[str, Any]] = {}
    k = params.RRF_K if rank_constant is None else max(0, int(rank_constant))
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
        for rank, item in enumerate(ranked, start=1):
            identity = _identity(item)
            if not identity:
                continue
            reciprocal_rank = weight / (k + rank)
            source = str(item.get("source") or "unknown")
            matched_sources = {source}
            inherited_sources = item.get("matched_sources")
            if isinstance(inherited_sources, list):
                matched_sources.update(
                    str(value) for value in inherited_sources if value
                )
            backend_scores = _backend_scores(item, source)
            prior = fused.get(identity)
            if prior is None:
                fused[identity] = {
                    "item": dict(item),
                    "score": reciprocal_rank,
                    "best_rank": (rank, list_index),
                    "matched_sources": matched_sources,
                    "backend_scores": backend_scores,
                }
                continue
            prior["score"] += reciprocal_rank
            prior["matched_sources"].update(matched_sources)
            for name, values in backend_scores.items():
                existing = prior["backend_scores"].setdefault(name, [])
                existing.extend(value for value in values if value not in existing)
            if (rank, list_index) < prior["best_rank"]:
                prior["item"] = dict(item)
                prior["best_rank"] = (rank, list_index)

    ordered = sorted(
        fused.items(),
        key=lambda pair: (-pair[1]["score"], pair[0]),
    )[: params.MAX_MERGED_EVIDENCE if limit is None else max(1, min(int(limit), 500))]
    evidence = []
    for _, value in ordered:
        item = value["item"]
        item["score"] = value["score"]
        item["matched_sources"] = sorted(value["matched_sources"])
        item["backend_scores"] = {
            source: scores for source, scores in sorted(value["backend_scores"].items())
        }
        evidence.append(item)
    return evidence
