"""BD Docling Graph agent for processed-book knowledge graph extraction."""
from __future__ import annotations
import domains
from . import service
from .... import prompts

from typing import Any


def graph_extractor(model: Any, *, timeout_s: float = 180.0) -> service.GraphExtractionAgent:
    """Build the BD graph extraction agent with usage attribution and prompt."""
    configured_model = model.with_config(
        config = {
            "callbacks": [domains.settings.llm_counter.service.LLMCounterCallback()],
        },
    )
    return service.GraphExtractionAgent(
        model = configured_model,
        instructions = prompts.ingestion.graph_extractor.prompts.get_system_prompt(),
        timeout_s = timeout_s,
    )
