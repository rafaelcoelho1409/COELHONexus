"""YCS Docling Graph agent for transcript knowledge-graph extraction."""

from __future__ import annotations
import domains
from . import params, service
from .... import prompts

from typing import Any


def graph_model(model: Any, *, run_id: str | None = None) -> Any:
    """Attach per-run token attribution; the ingestion graph supplies tracing."""
    if not run_id:
        return model
    return model.with_config(
        config={
            "callbacks": [
                domains.settings.llm_counter.service.LLMCounterCallback()
            ],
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
            "coelhonexus.ycs.ingestion.prompt.graph_extractor",
            prompts.ingestion.graph_extractor.prompts.SYSTEM_PROMPT,
        )
    return service.GraphExtractionAgent(
        model=configured_model,
        instructions=instructions,
        timeout_s=timeout_s,
    )
