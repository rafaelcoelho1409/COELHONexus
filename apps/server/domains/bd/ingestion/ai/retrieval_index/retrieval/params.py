"""Limits for BD retrieval coordination and evidence ranking."""

import math
import os


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return value if value >= minimum else default


def _env_weight(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) and value >= 0 else default


MAX_QUERY_CHARS = 1000
RETRIEVAL_TIMEOUT_S = 90.0
RERANKER_INIT_RETRY_COOLDOWN_S = 60.0
RRF_K = _env_int("BD_ASK_RRF_K", 60)
RRF_SOURCE_WEIGHTS = {
    source: _env_weight(f"BD_ASK_RRF_WEIGHT_{source.upper()}", 1.0)
    for source in ("elasticsearch", "qdrant", "neo4j")
}
MAX_MERGED_EVIDENCE = 20
