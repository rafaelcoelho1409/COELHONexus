"""Dataset fixture and experiment-result helpers (pure, deterministic)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def read_fixture_items(fixture_dir: str | Path) -> list[dict[str, Any]]:
    """Read and validate the checked-in Langfuse `inputs.json` fixture."""
    fixture_path = Path(fixture_dir) / "inputs.json"
    try:
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"Could not read dataset fixture: {fixture_path}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"Dataset fixture is not valid JSON: {fixture_path}") from error

    if not isinstance(payload, list) or not payload:
        raise ValueError("Dataset fixture must contain a non-empty JSON array")

    items = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, Mapping):
            raise ValueError(f"Dataset fixture item {index} must be an object")
        input_data = item.get("input")
        expected_output = item.get("expected_output")
        metadata = item.get("metadata", {})
        if not isinstance(input_data, Mapping):
            raise ValueError(f"Dataset fixture item {index} must contain an input object")
        if not isinstance(expected_output, Mapping):
            raise ValueError(
                f"Dataset fixture item {index} must contain an expected_output object"
            )
        if not isinstance(metadata, Mapping):
            raise ValueError(f"Dataset fixture item {index} metadata must be an object")
        items.append(
            {
                "input": dict(input_data),
                "expected_output": dict(expected_output),
                "metadata": dict(metadata),
                "id": index,
            }
        )
    return items


def stable_item_id(dataset_name: str, fixture_id: int) -> str:
    """Create a deterministic Langfuse item ID so fixture rows are upserted."""
    identity = f"{dataset_name}:{fixture_id}".encode("utf-8")
    return f"cn-{hashlib.sha256(identity).hexdigest()[:32]}"


def item_value(item: Any, name: str, default: Any = None) -> Any:
    """Read an experiment item field from either an SDK model or mapping."""
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)


def result_scores(result: Any, *, score_name: str) -> list[float]:
    """Extract numeric evaluations with `score_name` from an experiment result."""
    item_results = item_value(result, "item_results", ()) or ()
    scores = []
    for item_result in item_results:
        evaluations = item_value(item_result, "evaluations", ()) or ()
        for evaluation in evaluations:
            if item_value(evaluation, "name") != score_name:
                continue
            value = item_value(evaluation, "value")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            scores.append(float(value))
    return scores
