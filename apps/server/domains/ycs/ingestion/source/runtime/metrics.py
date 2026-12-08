"""Metrics recorded for YCS ingestion and embedding migration runs."""

from __future__ import annotations

import infra


def record_ycs_ingest_run(*, kind: str, outcome: str, duration_s: float) -> None:
    """Record one run. ``kind`` identifies the pipeline and outcome is ``ok`` or ``error``."""
    try:
        attrs = {
            "coelhonexus.ycs.ingestion.kind": kind,
            "coelhonexus.ycs.ingestion.outcome": outcome,
        }
        if (
            inst := infra.opentelemetry.service.get_instrument("ycs_ingest_run_total")
        ) is not None:
            inst.add(1, attributes=attrs)
        if (
            inst := infra.opentelemetry.service.get_instrument(
                "ycs_ingest_run_duration"
            )
        ) is not None:
            inst.record(duration_s, attributes=attrs)
    except Exception:
        pass
