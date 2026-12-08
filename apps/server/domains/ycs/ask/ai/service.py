"""Shared services for adaptive YCS Ask graph runtimes and workflow metrics."""

from __future__ import annotations

from typing import Any

import ai
import infra

from . import entities


def build_runtime(
    *,
    retrievers: dict[str, Any],
    model: Any,
    fast_model: Any | None = None,
    neo4j_graph: Any | None = None,
    checkpointer: Any | None = None,
) -> entities.AskRuntime:
    """Bind caller-provided dependencies to the shared adaptive Ask graph."""
    context = ai.ycs.graphs.ask.adaptive.entities.AskContext(
        retrievers=retrievers,
        model=model,
        fast_model=fast_model,
        neo4j_graph=neo4j_graph,
    )
    graph = ai.ycs.graphs.ask.adaptive.graphs.adaptive_rag_graph(
        checkpointer=checkpointer,
    )
    return entities.AskRuntime(graph=graph, context=context)


def record_ask_run(
    *,
    route: str,
    mode: str,
    outcome: str,
    grounded: bool | None = None,
    duration_s: float | None = None,
    citation_count: int | None = None,
) -> None:
    attrs = {
        "coelhonexus.ycs.ask.route": route or "unknown",
        "coelhonexus.ycs.ask.mode": mode or "unknown",
        "coelhonexus.ycs.ask.outcome": outcome or "unknown",
    }
    try:
        if (
            inst := infra.opentelemetry.service.get_instrument("ycs_ask_run_total")
        ) is not None:
            inst.add(1, attributes=attrs)
        if (
            duration_s is not None
            and (
                inst := infra.opentelemetry.service.get_instrument(
                    "ycs_ask_run_duration"
                )
            )
            is not None
        ):
            inst.record(max(duration_s, 0.0), attributes=attrs)
        if (
            citation_count is not None
            and (
                inst := infra.opentelemetry.service.get_instrument("ycs_citation_count")
            )
            is not None
        ):
            inst.record(max(citation_count, 0), attributes=attrs)
        if (
            grounded
            and (
                inst := infra.opentelemetry.service.get_instrument("ycs_grounded_total")
            )
            is not None
        ):
            inst.add(1, attributes=attrs)
    except Exception:
        pass


def record_retrieved_docs(*, route: str, mode: str, count: int) -> None:
    try:
        if (
            inst := infra.opentelemetry.service.get_instrument("ycs_retrieved_docs")
        ) is not None:
            inst.record(
                max(count, 0),
                attributes={
                    "coelhonexus.ycs.ask.route": route or "unknown",
                    "coelhonexus.ycs.ask.mode": mode or "unknown",
                },
            )
    except Exception:
        pass


def record_subquestion(*, route: str, outcome: str) -> None:
    try:
        if (
            inst := infra.opentelemetry.service.get_instrument("ycs_subquestion_total")
        ) is not None:
            inst.add(
                1,
                attributes={
                    "coelhonexus.ycs.ask.route": route or "unknown",
                    "coelhonexus.ycs.ask.outcome": outcome or "unknown",
                },
            )
    except Exception:
        pass
