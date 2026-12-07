"""OpenTelemetry node tracing configured for the YCS Ask graph."""

from __future__ import annotations

import infra


traced = infra.opentelemetry.service.node_tracer(
    prefix="ycs",
    workflow="ycs_ask",
    stage="ycs",
    span_prefix="ycs.node",
    state_attrs=lambda state: {
        "thread_id": state.get("thread_id") or "",
        "question": (state.get("question") or "")[:200],
    },
)
