"""Configure the YCS chat model for Docling Graph transcript extraction."""
from __future__ import annotations

from typing import Any

import domains


def graph_model(model: Any, *, run_id: str | None = None) -> Any:
    """Attach Langfuse tracing and per-run token attribution to the chat model."""
    langfuse_callback = domains.settings.observability.service.build_langfuse_callback()
    callbacks = [langfuse_callback] if langfuse_callback is not None else []
    if run_id:
        callbacks.append(
            domains.settings.llm_counter.service.LLMCounterCallback(
                emit_otel_span=langfuse_callback is None,
            )
        )
    if not callbacks:
        return model
    return model.with_config(
        config={
            "callbacks": callbacks,
        },
    )
