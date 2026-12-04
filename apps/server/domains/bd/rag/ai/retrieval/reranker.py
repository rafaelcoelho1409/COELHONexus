"""Bounded FlashRank cross-encoder reranking for BD Ask evidence."""
from __future__ import annotations

import time
from threading import Lock
from typing import Any


_ranker: Any | None = None
_ranker_lock = Lock()
_retry_after = 0.0


def rerank_evidence(
    query: str,
    evidence: list[dict[str, Any]],
    *,
    top_k: int,
    char_cap: int,
) -> list[dict[str, Any]]:
    """Return copies of the top evidence records ordered by cross-encoder score."""
    if not evidence or top_k <= 0:
        return []

    global _ranker, _retry_after
    if _ranker is None:
        with _ranker_lock:
            if _ranker is None:
                if time.monotonic() < _retry_after:
                    raise RuntimeError("FlashRank initialization is in its retry cooldown")
                try:
                    from flashrank import Ranker

                    _ranker = Ranker()
                except Exception:
                    _retry_after = time.monotonic() + 60.0
                    raise

    from flashrank import RerankRequest

    passages = []
    for index, item in enumerate(evidence):
        citation = item.get("citation") or {}
        title = str(citation.get("title") or "").strip()
        text = str(item.get("text") or "").strip()
        passages.append({
            "id": index,
            "text": f"{title}\n{text}"[:char_cap],
        })

    results = _ranker.rerank(RerankRequest(query = query, passages = passages))
    ordered: list[dict[str, Any]] = []
    seen: set[int] = set()
    for rank, result in enumerate(results[:top_k], start = 1):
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
