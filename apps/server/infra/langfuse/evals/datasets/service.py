"""Langfuse dataset synchronization and evaluation orchestration (I/O shell)."""

from __future__ import annotations
import infra
from . import domain, params

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any


def upload_dataset_from_fixtures(
    fixture_dir: str | Path,
    *,
    dataset_name: str,
    description: str,
) -> int:
    """Create a dataset if needed and upsert every checked-in fixture row."""
    items = domain.read_fixture_items(fixture_dir)
    client = infra.langfuse.service.get_client()
    if client is None:
        raise RuntimeError("Langfuse client is unavailable")

    try:
        client.get_dataset(dataset_name)
    except Exception as error:
        if not infra.langfuse.domain.is_not_found(error):
            raise RuntimeError(
                f"Could not read Langfuse dataset {dataset_name} "
                f"({type(error).__name__})"
            ) from error
        client.create_dataset(name=dataset_name, description=description)

    for item in items:
        client.create_dataset_item(
            id=domain.stable_item_id(dataset_name, item["id"]),
            dataset_name=dataset_name,
            input=item["input"],
            expected_output=item["expected_output"],
            metadata=item["metadata"],
        )
    client.flush()
    return len(items)


async def run_dataset_eval(
    dataset_name: str,
    *,
    run_name: str,
    runner: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    judge: Callable[
        [dict[str, Any], dict[str, Any], dict[str, Any]],
        Awaitable[float | None],
    ],
    score_name: str,
    max_concurrency: int = params.EXPERIMENT_MAX_CONCURRENCY,
) -> Any:
    """Run a Langfuse dataset experiment with an async product task and judge."""
    client = infra.langfuse.service.get_client()
    if client is None:
        raise RuntimeError("Langfuse client is unavailable")
    dataset = client.get_dataset(dataset_name)
    dataset_items = getattr(dataset, "items", None)
    if not dataset_items:
        raise ValueError(f"Langfuse dataset {dataset_name} contains no items")

    async def task(*, item: Any, **_: Any) -> dict[str, Any]:
        input_data = domain.item_value(item, "input", {})
        if not isinstance(input_data, dict):
            raise ValueError("Langfuse dataset item input must be an object")
        return await runner(input_data)

    async def evaluate(
        *,
        item: Any = None,
        input: Any = None,
        output: Any = None,
        expected_output: Any = None,
        **_: Any,
    ) -> Any:
        input_data = input
        expected = expected_output
        if item is not None:
            if input_data is None:
                input_data = domain.item_value(item, "input", {})
            if expected is None:
                expected = domain.item_value(item, "expected_output", {})
        if not isinstance(input_data, dict):
            input_data = {}
        if not isinstance(expected, dict):
            expected = {}
        if not isinstance(output, dict):
            output = {}
        score = await judge(input_data, expected, output)
        return infra.langfuse.service.make_evaluation(
            name=score_name,
            value=float(score) if score is not None else None,
            comment="judge_failed" if score is None else None,
        )

    async def evaluate_run(*, item_results: Any, **_: Any) -> Any:
        scores = []
        for item_result in item_results:
            evaluations = domain.item_value(item_result, "evaluations", ()) or ()
            for evaluation in evaluations:
                value = domain.item_value(evaluation, "value")
                if (
                    domain.item_value(evaluation, "name") == score_name
                    and not isinstance(value, bool)
                    and isinstance(value, (int, float))
                ):
                    scores.append(float(value))
        average = sum(scores) / len(scores) if scores else None
        return infra.langfuse.service.make_evaluation(
            name=f"{score_name}.average",
            value=average,
            comment=(
                "mean_of_valid_item_scores"
                if average is not None
                else "no_valid_scores"
            ),
        )

    result = await asyncio.to_thread(
        dataset.run_experiment,
        name=run_name,
        description="COELHO Nexus YCS Ask relevance evaluation",
        task=task,
        evaluators=[evaluate],
        run_evaluators=[evaluate_run],
        max_concurrency=max(1, max_concurrency),
    )
    await asyncio.to_thread(client.flush)
    return result
