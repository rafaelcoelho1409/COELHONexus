"""Invocation helpers for the YCS Query DeepAgent."""

from __future__ import annotations
import domains
from . import agent
from ... import skills, tools

import contextlib
import json
from typing import Any

from langchain_core.messages import AIMessage


async def generate_query(
    *,
    backend: str,
    user_prompt: str,
    previous: str,
    session: tools.query.entities.QuerySession,
    repair_error: str | None = None,
    usage_id: str | None = None,
) -> AIMessage:
    """Invoke the YCS Query agent with its backend-pinned schema tools."""
    details = {
        "backend": backend,
        "user_request": user_prompt,
        "previous_query": previous,
        "validation_error": repair_error,
    }
    counter = domains.settings.llm_counter.service
    usage_context = (
        counter.llm_context(
            ns="ycs",
            run_id=usage_id,
            node_id=f"query_generate_{backend}",
            stage="query",
        )
        if usage_id
        else contextlib.nullcontext()
    )
    callbacks = [counter.LLMCounterCallback()] if usage_id else []
    with usage_context:
        query_agent = agent.query_agent()
        generation_attributes = (
            domains.settings.observability.service.langfuse_generation_attributes()
        )
        invocation_config: dict[str, Any] = {}
        if callbacks:
            invocation_config["callbacks"] = callbacks
        if generation_attributes:
            invocation_config["metadata"] = generation_attributes
        with domains.settings.observability.service.langfuse_callback_scope(
            invocation_config or None,
            app="ycs",
            feature="query",
        ) as traced_config:
            result = await query_agent.ainvoke(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": json.dumps(
                                details,
                                ensure_ascii=False,
                                default=str,
                            ),
                        }
                    ],
                    "files": skills.service.files_for("query_safety"),
                },
                config=traced_config,
                context=session,
            )
    messages = result.get("messages") if isinstance(result, dict) else None
    if isinstance(messages, list):
        for message in reversed(messages):
            if isinstance(message, AIMessage):
                return message
    raise ValueError("the YCS Query agent returned no assistant message")
