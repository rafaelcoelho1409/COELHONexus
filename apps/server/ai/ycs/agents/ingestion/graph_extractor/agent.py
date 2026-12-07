"""YCS Docling Graph agent for transcript knowledge-graph extraction."""
from __future__ import annotations
import domains
from . import params, service
from .... import prompts

from typing import Any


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


def graph_extractor(
    model: Any,
    *,
    run_id: str | None = None,
    timeout_s: float = params.DEFAULT_LLM_REQUEST_TIMEOUT_S,
) -> service.GraphExtractionAgent:
    """Build the YCS transcript graph agent with callbacks and its YCS prompt."""
    configured_model = graph_model(model, run_id=run_id)
    with domains.settings.observability.service.langfuse_asset_scope("ycs"):
        instructions = prompts.service.get_system_prompt(
            "ycs.rag.graph_extractor",
            prompts.ingestion.graph_extractor.prompts.SYSTEM_PROMPT,
        )
    return service.GraphExtractionAgent(
        model=configured_model,
        instructions=instructions,
        timeout_s=timeout_s,
    )
