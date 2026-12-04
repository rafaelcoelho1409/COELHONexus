"""Compare offline BD retrieval rankings against graded relevance judgments.

Input is JSONL. Each row has `query_id`, `question`, a `relevance` mapping
from stable evidence ID to a 0-3 relevance grade, and `rankings` mapping
variant names to ordered evidence ID lists. Optional `latency_ms` maps each
variant to its measured retrieval latency.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


def _deduplicate(values: list[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = str(value)
        if key and key not in seen:
            result.append(key)
            seen.add(key)
    return result


def _dcg(grades: list[float]) -> float:
    return sum((2**grade - 1) / math.log2(index + 2) for index, grade in enumerate(grades))


def _metrics(ranking: list[str], relevance: dict[str, float], k: int) -> dict[str, float]:
    head = ranking[:k]
    relevant_count = sum(grade > 0 for grade in relevance.values())
    found = [item for item in head if relevance.get(item, 0) > 0]
    first_relevant_rank = next((index for index, item in enumerate(head, start = 1)
                                if relevance.get(item, 0) > 0), None)
    actual = [relevance.get(item, 0) for item in head]
    ideal = sorted(relevance.values(), reverse = True)[:k]
    ideal_dcg = _dcg(ideal)
    return {
        "recall": len(found) / relevant_count if relevant_count else 0.0,
        "mrr": 1 / first_relevant_rank if first_relevant_rank else 0.0,
        "ndcg": _dcg(actual) / ideal_dcg if ideal_dcg else 0.0,
    }


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def evaluate(rows: list[dict[str, Any]], cutoffs: list[int]) -> dict[str, Any]:
    aggregate: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "query_count": 0,
        "latencies_ms": [],
        "citation_quality": {
            "valid_citations": 0,
            "supported_citations": 0,
            "total_citations": 0,
            "grounded_answers": 0,
            "answer_count": 0,
        },
        "scores": {k: {name: [] for name in ("recall", "mrr", "ndcg")} for k in cutoffs},
    })
    skipped_unjudged = 0
    judged_query_count = 0
    for row in rows:
        relevance_raw = row.get("relevance") or {}
        if not isinstance(relevance_raw, dict):
            raise ValueError(f"{row.get('query_id', '<unknown>')}: relevance must be an object")
        relevance = {str(key): max(0.0, float(value)) for key, value in relevance_raw.items()}
        if not any(grade > 0 for grade in relevance.values()):
            skipped_unjudged += 1
            continue
        judged_query_count += 1
        rankings = row.get("rankings") or {}
        if not isinstance(rankings, dict):
            raise ValueError(f"{row.get('query_id', '<unknown>')}: rankings must be an object")
        latencies = row.get("latency_ms") or {}
        citation_quality = row.get("citation_quality") or {}
        for variant, ranking_raw in rankings.items():
            if not isinstance(ranking_raw, list):
                raise ValueError(f"{row.get('query_id', '<unknown>')}: ranking {variant!r} must be a list")
            ranking = _deduplicate(ranking_raw)
            record = aggregate[str(variant)]
            record["query_count"] += 1
            for k in cutoffs:
                values = _metrics(ranking, relevance, k)
                for metric, value in values.items():
                    record["scores"][k][metric].append(value)
            if isinstance(latencies, dict) and variant in latencies:
                try:
                    latency = float(latencies[variant])
                    if math.isfinite(latency) and latency >= 0:
                        record["latencies_ms"].append(latency)
                except (TypeError, ValueError):
                    pass
            quality = citation_quality.get(variant) if isinstance(citation_quality, dict) else None
            if isinstance(quality, dict):
                totals = record["citation_quality"]
                total = max(0, int(quality.get("total_citations") or 0))
                totals["total_citations"] += total
                totals["valid_citations"] += min(
                    total, max(0, int(quality.get("valid_citations") or 0))
                )
                totals["supported_citations"] += min(
                    total, max(0, int(quality.get("supported_citations") or 0))
                )
                if isinstance(quality.get("answer_grounded"), bool):
                    totals["answer_count"] += 1
                    totals["grounded_answers"] += int(quality["answer_grounded"])

    variants: dict[str, Any] = {}
    for variant, record in sorted(aggregate.items()):
        variants[variant] = {
            "query_count": record["query_count"],
            "metrics": {
                str(k): {
                    metric: statistics.fmean(values) if values else 0.0
                    for metric, values in record["scores"][k].items()
                }
                for k in cutoffs
            },
            "latency_ms": {
                "mean": statistics.fmean(record["latencies_ms"])
                    if record["latencies_ms"] else None,
                "p95": _p95(record["latencies_ms"]),
                "sample_count": len(record["latencies_ms"]),
            },
            "citation_quality": {
                "citation_validity": (
                    record["citation_quality"]["valid_citations"]
                    / record["citation_quality"]["total_citations"]
                    if record["citation_quality"]["total_citations"] else None
                ),
                "citation_support_precision": (
                    record["citation_quality"]["supported_citations"]
                    / record["citation_quality"]["total_citations"]
                    if record["citation_quality"]["total_citations"] else None
                ),
                "grounded_answer_rate": (
                    record["citation_quality"]["grounded_answers"]
                    / record["citation_quality"]["answer_count"]
                    if record["citation_quality"]["answer_count"] else None
                ),
                "citation_count": record["citation_quality"]["total_citations"],
                "answer_count": record["citation_quality"]["answer_count"],
            },
        }
    return {
        "judged_query_count": judged_query_count,
        "skipped_unjudged_query_count": skipped_unjudged,
        "cutoffs": cutoffs,
        "variants": variants,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument("judgments", type = Path, help = "JSONL file of judged rankings")
    parser.add_argument("--k", type = int, nargs = "+", default = [5, 10, 20],
                        help = "ranking cutoffs to report (default: 5 10 20)")
    args = parser.parse_args()
    if any(k <= 0 for k in args.k):
        parser.error("all --k values must be positive")
    rows = []
    with args.judgments.open(encoding = "utf-8") as handle:
        for line_number, line in enumerate(handle, start = 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise SystemExit(f"{args.judgments}:{line_number}: invalid JSON: {error}") from error
            if not isinstance(row, dict):
                raise SystemExit(f"{args.judgments}:{line_number}: each row must be a JSON object")
            rows.append(row)
    print(json.dumps(evaluate(rows, sorted(set(args.k))), indent = 2, sort_keys = True))


if __name__ == "__main__":
    main()
