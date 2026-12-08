"""YCS ragas_relevance eval runner.

For each dataset item, attempt a real YCS Ask via in-cluster httpx to
`/api/v1/ycs/ask/search` (fast mode). When the cluster has no
ingested data (the answer will be ungrounded LLM output), the judge
still scores relevance against the reference answer.

Run inside the server container:
    kubectl exec -i -n coelhonexus-dev <pod> -c coelhonexus-server -- \\
        bash -c "PYTHONPATH=/app python /app/scripts/observability/run_ragas_relevance_eval.py"
"""
from __future__ import annotations

import domains, infra

import argparse
import asyncio
import datetime
import logging
import uuid
from functools import partial

import httpx


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)


DATASET_NAME = "coelhonexus.ycs.ask.dataset.qa_pairs.v1"
SCORE_NAME = "coelhonexus.ycs.ask.score.relevance"


async def ycs_ask_runner(input_: dict) -> dict:
    """Hit /api/v1/ycs/ask/search; return an empty answer when the call fails."""
    payload = {
        "question": input_.get("question", ""),
        "thread_id": f"langfuse-eval-{uuid.uuid4().hex}",
        "force_mode": "fast",
        "channel_ids": input_.get("channel_ids", []),
        "max_retries": 0,
    }
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                "http://localhost:8000/api/v1/ycs/ask/search",
                json=payload,
            )
            r.raise_for_status()
            data = r.json()
            return {
                "answer": data.get("answer", "") or "",
                "grounded": data.get("grounded", False),
                "sources": data.get("retrieval_sources", []),
            }
    except Exception as error:
        logging.warning("[ragas-runner] /search failed (%s)", type(error).__name__)
        return {"answer": "", "grounded": False, "sources": []}


async def main(arguments: argparse.Namespace) -> int:
    run_name = (
        "coelhonexus.ycs.ask.eval.relevance."
        f"{datetime.datetime.now(datetime.timezone.utc):%Y%m%d-%H%M%S}"
    )
    judge = partial(
        infra.langfuse.evals.judges.service.ragas_relevance,
        chat_fn=domains.settings.chat.service.chat_judge_async,
    )
    result = await infra.langfuse.evals.datasets.service.run_dataset_eval(
        DATASET_NAME,
        run_name=run_name,
        runner=ycs_ask_runner,
        judge=judge,
        score_name=SCORE_NAME,
        max_concurrency=arguments.max_concurrency,
    )
    scores = infra.langfuse.evals.datasets.domain.result_scores(
        result,
        score_name=SCORE_NAME,
    )
    average = sum(scores) / len(scores) if scores else 0.0
    logging.info(
        "[ragas-eval] dataset=%s run=%s scored=%s average=%.3f minimum=%.3f",
        DATASET_NAME,
        run_name,
        len(scores),
        average,
        arguments.min_average,
    )
    experiment_url = getattr(result, "experiment_url", None)
    if experiment_url:
        logging.info("[ragas-eval] Langfuse results: %s", experiment_url)
    passed = len(scores) >= arguments.min_items and average >= arguments.min_average
    if not passed:
        logging.error(
            "[ragas-eval] gate failed: required %s scores >= %.3f; got %s at %.3f",
            arguments.min_items,
            arguments.min_average,
            len(scores),
            average,
        )
    return 0 if passed else 1


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the YCS Ask relevance evaluation."
    )
    parser.add_argument("--min-average", type=float, default=3.5)
    parser.add_argument("--min-items", type=int, default=5)
    parser.add_argument("--max-concurrency", type=int, default=3)
    arguments = parser.parse_args()
    if arguments.min_items <= 0 or arguments.max_concurrency <= 0:
        parser.error("--min-items and --max-concurrency must be positive")
    if not 1.0 <= arguments.min_average <= 5.0:
        parser.error("--min-average must be between 1 and 5")
    return arguments


if __name__ == "__main__":
    infra.opentelemetry.service.init_otel()
    raise SystemExit(asyncio.run(main(_arguments())))
