"""Invocation helpers for the BD Query DeepAgent."""
from __future__ import annotations
from . import agent
from .... import skills, tools

import contextlib
import domains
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
    """Invoke the BD Query DeepAgent with backend-scoped schema tools."""
    details = {
        "backend": backend,
        "user_request": user_prompt,
        "previous_query": previous,
        "validation_error": repair_error,
    }
    counter = domains.settings.llm_counter.service
    usage_context = (
        counter.llm_context(
            ns = "bd",
            run_id = usage_id,
            node_id = f"query_generate_{backend}",
            stage = "query",
        )
        if usage_id
        else contextlib.nullcontext()
    )
    callbacks = [counter.LLMCounterCallback()] if usage_id else None
    with usage_context:
        result = await agent.query_agent().ainvoke({
            "messages": [{
                "role": "user",
                "content": json.dumps(details, ensure_ascii = False, default = str),
            }],
            "files": skills.service.files_for("query_drafter"),
        }, config = {"callbacks": callbacks} if callbacks else None, context = session)
    messages = result.get("messages") if isinstance(result, dict) else None
    if isinstance(messages, list):
        for message in reversed(messages):
            if isinstance(message, AIMessage):
                return message
    raise ValueError("the BD Query agent returned no assistant message")
