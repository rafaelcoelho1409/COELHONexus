"""Value objects and stateful entities this package manipulates.

Two unrelated concerns share this file because both are genuine "things",
not orchestration: the central metric registry (a plain value object per
instrument), and the log-dedup filter (a stateful entity with a real
invariant — see DedupeRateLimitFilter). Neither belongs in service.py,
which is I/O only.
"""

from __future__ import annotations
from . import domain, params

import logging
import time
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """`name` is the wire name that lands in Mimir."""

    key: str
    name: str
    description: str
    kind: Literal["counter", "histogram"]
    unit: str = ""


INSTRUMENTS: tuple[MetricSpec, ...] = (
    MetricSpec(
        key="ycs_ask_run_duration",
        name="coelhonexus.ycs.ask.run.duration",
        description="End-to-end YCS Ask wall-clock duration",
        kind="histogram",
        unit="s",
    ),
    MetricSpec(
        key="ycs_ask_run_total",
        name="coelhonexus.ycs.ask.runs",
        description=(
            "YCS Ask run count by coelhonexus.ycs.ask.route, .mode, and .outcome"
        ),
        kind="counter",
        unit="{run}",
    ),
    MetricSpec(
        key="ycs_retrieved_docs",
        name="coelhonexus.ycs.ask.documents.retrieved",
        description="Documents retrieved before grading by YCS Ask route and mode",
        kind="histogram",
        unit="{document}",
    ),
    MetricSpec(
        key="ycs_graded_docs",
        name="coelhonexus.ycs.ask.documents.graded",
        description="Documents kept after grading by YCS Ask route and mode",
        kind="histogram",
        unit="{document}",
    ),
    MetricSpec(
        key="ycs_rewrite_total",
        name="coelhonexus.ycs.ask.query.rewrites",
        description="YCS query rewrite count by route and outcome",
        kind="counter",
        unit="{rewrite}",
    ),
    MetricSpec(
        key="ycs_subquestion_total",
        name="coelhonexus.ycs.ask.subquestions",
        description="YCS deep-mode sub-question count by route and outcome",
        kind="counter",
        unit="{subquestion}",
    ),
    MetricSpec(
        key="ycs_citation_count",
        name="coelhonexus.ycs.ask.citations",
        description="Citation count per YCS answer by route, mode, and outcome",
        kind="histogram",
        unit="{citation}",
    ),
    MetricSpec(
        key="ycs_grounded_total",
        name="coelhonexus.ycs.ask.grounded.answers",
        description="Grounded YCS answers by route and mode",
        kind="counter",
        unit="{answer}",
    ),
    MetricSpec(
        key="gen_ai_call_duration",
        name="coelhonexus.ai.call.duration",
        description=(
            "LLM/embedding call duration with application operation and model attributes "
            "plus the application outcome"
        ),
        kind="histogram",
        unit="s",
    ),
    MetricSpec(
        key="gen_ai_call_total",
        name="coelhonexus.ai.calls",
        description="LLM/embedding call count by application operation, model, and outcome",
        kind="counter",
        unit="{call}",
    ),
    MetricSpec(
        key="gen_ai_usage_tokens",
        name="coelhonexus.ai.token.usage",
        description="Token usage by operation, model, and token type ∈ {input, output}",
        kind="histogram",
        unit="{token}",
    ),
    MetricSpec(
        key="ycs_ingest_run_duration",
        name="coelhonexus.ycs.ingestion.run.duration",
        description=(
            "YCS extract/ingest run duration by coelhonexus.ycs.ingestion.kind "
            "and .outcome; kind ∈ "
            "{extract_videos, extract_channel, extract_playlist, embedding_migration}, outcome"
        ),
        kind="histogram",
        unit="s",
    ),
    MetricSpec(
        key="ycs_ingest_run_total",
        name="coelhonexus.ycs.ingestion.runs",
        description="YCS extract/ingest run count by kind and outcome ∈ {ok, error}",
        kind="counter",
        unit="{run}",
    ),
    MetricSpec(
        key="workflow_node_duration",
        name="coelhonexus.workflow.node.duration",
        description=(
            "LangGraph workflow node duration by workflow, stage, node, and outcome"
        ),
        kind="histogram",
        unit="s",
    ),
    MetricSpec(
        key="workflow_node_runs",
        name="coelhonexus.workflow.node.runs",
        description=(
            "LangGraph workflow node runs by workflow, stage, node, and outcome"
        ),
        kind="counter",
        unit="{run}",
    ),
    MetricSpec(
        key="bd_workflow_duration",
        name="coelhonexus.bd.workflow.duration",
        description="BD workflow duration by feature and outcome",
        kind="histogram",
        unit="s",
    ),
    MetricSpec(
        key="bd_workflow_runs",
        name="coelhonexus.bd.workflow.runs",
        description="BD workflow runs by feature and outcome",
        kind="counter",
        unit="{run}",
    ),
)


class DedupeRateLimitFilter(logging.Filter):
    """OTLP export-failure log-spam dampener. First-then-suppress per
    (logger, level, msg-prefix) preserves the initial degradation signal
    without flooding app logs when the collector is unreachable.

    A real invariant lives on the instance — a given key only passes once
    per `interval_s` window (tracked in `_last`) — which is why this is a
    class with a mutating method rather than a free function in domain.py.
    The key computation itself IS pure, so it's delegated to
    `domain.dedupe_key` instead of inlined here.
    """

    def __init__(self, interval_s: float = params.DEDUPE_LOG_INTERVAL_S):
        super().__init__()
        self._interval = interval_s
        self._last: dict = {}

    def filter(self, record: logging.LogRecord) -> bool:
        key = domain.dedupe_key(record)
        now = time.monotonic()
        prev = self._last.get(key)
        if prev is None or (now - prev) >= self._interval:
            self._last[key] = now
            return True
        return False


class TraceContextFormatter(logging.Formatter):
    """Append active trace identifiers while preserving the configured format."""

    def __init__(self, base: logging.Formatter) -> None:
        super().__init__()
        self._base = base

    def format(self, record: logging.LogRecord) -> str:
        message = self._base.format(record)
        trace_id = getattr(record, "otelTraceID", None)
        span_id = getattr(record, "otelSpanID", None)
        if (
            not trace_id
            or not span_id
            or trace_id in {"0", "0" * 32}
            or span_id in {"0", "0" * 16}
            or "trace_id=" in message
        ):
            return message
        return f"{message} trace_id={trace_id} span_id={span_id}"


# One shared instance — service.py attaches it to every noisy OTel logger.
DEDUPE_LOG_FILTER = DedupeRateLimitFilter()
