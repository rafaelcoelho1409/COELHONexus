"""Invocation helpers for the YCS Query DeepAgent."""
from __future__ import annotations
import domains
from . import agent
from ... import skills, tools

import contextlib
import json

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
            ns = "ycs",
            run_id = usage_id,
            node_id = f"query_generate_{backend}",
            stage = "query",
        )
        if usage_id
        else contextlib.nullcontext()
    )
    langfuse_callback = domains.settings.observability.service.build_langfuse_callback()
    callbacks = [
        callback
        for callback in (
            langfuse_callback,
            counter.LLMCounterCallback(emit_otel_span=langfuse_callback is None)
            if usage_id
            else None,
        )
        if callback is not None
    ]
    with usage_context:
        query_agent = agent.query_agent()
        generation_attributes = (
            domains.settings.observability.service.langfuse_generation_attributes()
        )
        result = await query_agent.ainvoke({
            "messages": [{
                "role": "user",
                "content": json.dumps(details, ensure_ascii = False, default = str),
            }],
            "files": skills.service.files_for("query_safety"),
        }, config={
            "callbacks": callbacks,
            "metadata": generation_attributes,
        } if callbacks or generation_attributes else None, context=session)
    messages = result.get("messages") if isinstance(result, dict) else None
    if isinstance(messages, list):
        for message in reversed(messages):
            if isinstance(message, AIMessage):
                return message
    raise ValueError("the YCS Query agent returned no assistant message")
