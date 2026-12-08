"""Bootstrap Langfuse datasets mounted at `/etc/langfuse-fixtures/`.

This uploads the YCS QA fixtures mounted at
`/etc/langfuse-fixtures/ycs/qa_pairs` to LangFuse as a versioned dataset.

Run inside the server container (the only place `langfuse` Python SDK +
`langfuse.<host>` env vars are reliably available):

    kubectl exec -i -n coelhonexus-dev <server-pod> -c coelhonexus-server -- \
        bash -c "PYTHONPATH=/app python /app/scripts/observability/bootstrap_datasets.py"

Idempotent: fixture rows use stable item IDs and are upserted when the
checked-in fixture changes. Safe to re-run after fixture edits.

If Langfuse is unreachable or credentials are missing, the script reports
the failure and exits nonzero. The main application pipeline is not affected.
"""
from __future__ import annotations

import infra

import logging
import sys


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("bootstrap_datasets")


# Mapping fixture_dir → (dataset_name, description).
DATASETS = [
    (
        "/etc/langfuse-fixtures/ycs/qa_pairs",
        "coelhonexus.ycs.ask.dataset.qa_pairs.v1",
        "YCS Ask-pipeline Q/A pairs — graded by the RAGAS-style relevance judge.",
    ),
]


def main() -> int:
    total_synchronized = 0
    n_datasets_succeeded = 0

    for fixture_dir, dataset_name, description in DATASETS:
        logger.info("Syncing %s from %s", dataset_name, fixture_dir)
        try:
            n = infra.langfuse.evals.datasets.service.upload_dataset_from_fixtures(
                fixture_dir,
                dataset_name=dataset_name,
                description=description,
            )
        except Exception as exc:
            logger.warning(
                "Dataset sync failed for %s (%s)",
                dataset_name,
                type(exc).__name__,
            )
            continue
        if n > 0:
            n_datasets_succeeded += 1
            total_synchronized += n
            logger.info("%s: %d fixture item(s) synchronized", dataset_name, n)
        else:
            logger.info("%s: no fixture items synchronized", dataset_name)

    logger.info(
        "done — %d/%d datasets succeeded, %d fixture items synchronized",
        n_datasets_succeeded,
        len(DATASETS),
        total_synchronized,
    )
    return 0 if n_datasets_succeeded == len(DATASETS) else 1


if __name__ == "__main__":
    sys.exit(main())
